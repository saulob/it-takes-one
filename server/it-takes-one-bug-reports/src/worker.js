import { DurableObject } from 'cloudflare:workers';

import { handleAdmin, isAdminPath } from './admin.js';
import { handlePublic, reply } from './api.js';
import { ReportService } from './service.js';

export class ItTakesOneReportDesk extends DurableObject {
  constructor(ctx, env) {
    super(ctx, env);
    const sql = ctx.storage.sql;
    ctx.blockConcurrencyWhile(async () => {
      this.service = new ReportService({
        sql: {
          all: (query, ...args) => sql.exec(query, ...args).toArray(),
          get: (query, ...args) => sql.exec(query, ...args).toArray()[0],
          run: (query, ...args) => {
            sql.exec(query, ...args.map((arg) => (arg instanceof Uint8Array ? arg.buffer.slice(arg.byteOffset, arg.byteOffset + arg.byteLength) : arg)));
          },
          transaction: (work) => ctx.storage.transactionSync(work),
        },
        now: () => Date.now(),
        randomBytes: (count) => crypto.getRandomValues(new Uint8Array(count)),
        log: (text) => console.log(text),
      });
    });
  }

  file(report, dump, sender, address) {
    return this.service.file(report, dump, sender, address);
  }

  find(request, address) {
    return this.service.find(request, address);
  }

  startDump(claim, address) {
    return this.service.startDump(claim, address);
  }

  appendDumpChunk(claim, offset, frameBytes, address) {
    return this.service.appendDumpChunk(claim, offset, new Uint8Array(frameBytes), address);
  }

  endDump(claim, address) {
    return this.service.endDump(claim, address);
  }

  statuses(claims, address) {
    return this.service.statuses(claims, address);
  }

  read(claim, address) {
    return this.service.read(claim, address);
  }

  feedback(feedback, address) {
    return this.service.feedback(feedback, address);
  }

  reports() {
    return this.service.reportsList();
  }

  report(ticket) {
    return this.service.reportForAdmin(ticket);
  }

  reportDump(ticket) {
    return this.service.reportDump(ticket);
  }

  setReportStatus(ticket, change) {
    return this.service.setReportStatus(ticket, change);
  }

  deleteReport(ticket) {
    return this.service.deleteReport(ticket);
  }
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const desk = env.REPORTS.get(env.REPORTS.idFromName('global'));
    const log = (text) => console.log(text);
    if (isAdminPath(url.pathname)) return handleAdmin(request, env, desk, log);
    return handlePublic(request, env, desk, log).catch((error) => {
      log(`reports: ${error?.message ?? error}`);
      return reply({ error: 'unavailable' }, 502);
    });
  },
};
