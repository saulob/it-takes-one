import { PROTECTION, RateLimiter } from './limits.js';
import { DUMP_FRAME, REPORT, ReportDesk, isMinidump } from './reports.js';
import { digestsMatch, toHex } from './sha256.js';

export const SERVICE = 'it-takes-one-bug-report';
export const PROTOCOL = 1;

const TICKET_ALPHABET = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789';
const TICKET_LENGTH = 6;

export class ReportService {
  constructor(host) {
    this.host = host;
    host.sql.run('CREATE TABLE IF NOT EXISTS service_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)');
    let salt = host.sql.get('SELECT value FROM service_meta WHERE key = ?', 'salt')?.value;
    if (!salt) {
      salt = this.randomHex(32);
      host.sql.run('INSERT INTO service_meta (key, value) VALUES (?, ?)', 'salt', salt);
    }
    this.reports = new ReportDesk(host.sql, salt);
    this.guards = new Map();
  }

  limited(address, all, own) {
    const now = this.host.now();
    return [[own, address], [all, 'all']].some(([name, key]) => {
      if (!this.guards.has(name)) this.guards.set(name, new RateLimiter(PROTECTION[name]));
      return !this.guards.get(name).take(key, now);
    });
  }

  randomHex(byteCount) {
    return toHex(this.host.randomBytes(byteCount));
  }

  newTicket() {
    for (let attempt = 0; attempt < 32; attempt++) {
      const bytes = this.host.randomBytes(TICKET_LENGTH);
      let code = 'ITB-';
      for (let i = 0; i < TICKET_LENGTH; i++) code += TICKET_ALPHABET[bytes[i] & 31];
      if (!this.reports.taken(code)) return code;
    }
    throw new Error('could not allocate ticket');
  }

  file(report, dump, sender, address) {
    if (this.limited(address, 'submitAll', 'submitAddress')) return { code: 'limit' };
    const now = this.host.now();
    return this.host.sql.transaction(() => {
      const before = this.reports.filedBefore(sender.key);
      if (before) {
        if (!digestsMatch(before.receipt_hash, this.reports.receiptHash(sender.receipt))) return { code: 'bad_request', detail: 'receipt' };
        const kept = this.reports.dump(before.ticket);
        return {
          code: 'ok',
          ticket: before.ticket,
          submitted_at: before.submitted_ms,
          duplicate: true,
          ...(kept && !kept.complete && { dump: 'expected', dump_chunk_bytes: REPORT.dumpChunkBytes }),
        };
      }
      const refusal = this.reports.refusal(sender.clientId, address, now);
      if (refusal) return { code: refusal };
      const ticket = this.newTicket();
      this.reports.file(report, ticket, sender.clientId, address, now, dump);
      this.reports.track(ticket, sender, now);
      return {
        code: 'ok',
        ticket,
        submitted_at: now,
        ...(dump && { dump: 'expected', dump_chunk_bytes: REPORT.dumpChunkBytes }),
      };
    });
  }

  // Whether a request whose answer was lost had arrived; it files nothing.
  find(request, address) {
    if (this.limited(address, 'lookupAll', 'statusAddress')) return { code: 'limit' };
    const before = this.reports.filedBefore(request.key);
    if (!before || !digestsMatch(before.receipt_hash, this.reports.receiptHash(request.receipt))) return { code: 'not_found' };
    return { code: 'ok', ticket: before.ticket, submitted_at: before.submitted_ms };
  }

  startDump(claim, address) {
    if (this.limited(address, 'dumpAll', 'dumpAddress')) return { code: 'limit' };
    if (!this.reports.claimed(claim)) return { code: 'not_found' };
    this.reports.trimDumps(this.host.now());
    const dump = this.reports.dump(claim.ticket);
    if (!dump) return { code: 'bad_request', detail: 'no crash dump was announced for this report' };
    if (dump.complete) return { code: 'ok', stored: dump.bytes, bytes: dump.bytes, complete: true };
    return { code: 'ok', stored: this.reports.dumpStored(claim.ticket), bytes: dump.bytes, complete: false };
  }

  appendDumpChunk(claim, offset, frameBytes, address) {
    if (this.limited(address, 'dumpAll', 'dumpAddress')) return { code: 'limit' };
    if (!this.reports.claimed(claim)) return { code: 'not_found' };
    this.reports.trimDumps(this.host.now());
    const dump = this.reports.dump(claim.ticket);
    if (!dump) return { code: 'bad_request', detail: 'no crash dump was announced for this report' };
    if (dump.complete) return { code: 'ok', stored: dump.bytes, bytes: dump.bytes };
    if (frameBytes.length <= DUMP_FRAME.headerBytes ||
        frameBytes[0] !== DUMP_FRAME.magic[0] ||
        frameBytes[1] !== DUMP_FRAME.magic[1] ||
        frameBytes[2] !== DUMP_FRAME.version ||
        frameBytes[3] !== DUMP_FRAME.chunk) {
      return { code: 'bad_request', detail: 'invalid dump frame header' };
    }
    const data = frameBytes.subarray(DUMP_FRAME.headerBytes);
    if (data.length === 0 || data.length > REPORT.dumpChunkBytes) {
      return { code: 'too_large', detail: 'chunk size' };
    }
    const stored = this.reports.dumpStored(claim.ticket);
    if (!Number.isInteger(offset) || offset !== stored) {
      return { code: 'bad_request', detail: 'chunk offset mismatch', stored };
    }
    if (offset + data.length > dump.bytes) {
      return { code: 'too_large', detail: 'dump overflow' };
    }
    if (offset === 0 && !isMinidump(data)) {
      return { code: 'bad_request', detail: 'not a minidump' };
    }
    this.reports.appendDump(claim.ticket, offset, data);
    return { code: 'ok', stored: offset + data.length, bytes: dump.bytes };
  }

  endDump(claim, address) {
    if (this.limited(address, 'dumpAll', 'dumpAddress')) return { code: 'limit' };
    if (!this.reports.claimed(claim)) return { code: 'not_found' };
    const dump = this.reports.dump(claim.ticket);
    if (!dump) return { code: 'bad_request', detail: 'no crash dump was announced for this report' };
    if (!this.reports.completeDump(claim.ticket)) {
      return { code: 'dump_incomplete', detail: 'the dump is not complete', stored: this.reports.dumpStored(claim.ticket) };
    }
    return { code: 'ok', stored: dump.bytes, bytes: dump.bytes, complete: true };
  }

  statuses(claims, address) {
    if (this.limited(address, 'lookupAll', 'statusAddress')) return { code: 'limit' };
    return { code: 'ok', reports: this.reports.statuses(claims) };
  }

  read(claim, address) {
    if (this.limited(address, 'lookupAll', 'readAddress')) return { code: 'limit' };
    const report = this.reports.report(claim);
    return report ? { code: 'ok', report } : { code: 'not_found' };
  }

  feedback(feedback, address) {
    if (this.limited(address, 'lookupAll', 'statusAddress')) return { code: 'limit' };
    return this.host.sql.transaction(() => {
      const { state, code } = this.reports.answer(feedback, this.host.now());
      return state ? { code: 'ok', ...state } : { code };
    });
  }

  reportsList() {
    return this.reports.list();
  }

  reportForAdmin(ticket) {
    const stored = this.reports.get(ticket);
    if (!stored) return null;
    const status = this.reports.status(ticket);
    return { ...stored, ...status, ...this.reports.dumpSummary(ticket) };
  }

  reportDump(ticket) {
    const bytes = this.reports.dumpContent(ticket);
    return bytes ? { bytes } : null;
  }

  setReportStatus(ticket, change) {
    return this.reports.setStatus(ticket, change, this.host.now());
  }

  deleteReport(ticket) {
    return this.reports.remove(ticket);
  }
}
