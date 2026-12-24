// The service on this PC alone, for development and the launcher's own tests. It answers on 127.0.0.1 only.
//   node local/server.js [--port 8787] [--db reports.sqlite]
// The admin token comes from ITO_BUG_REPORT_ADMIN_TOKEN; without it the dashboard is not configured.
// It ends when its standard input closes, so a test that dies takes it along.
import { createServer } from 'node:http';
import { parseArgs } from 'node:util';

import { handleAdmin, isAdminPath } from '../src/admin.js';
import { handlePublic } from '../src/api.js';
import { localDesk, localService } from './host.js';

const { values } = parseArgs({ options: { port: { type: 'string', default: '8787' }, db: { type: 'string', default: ':memory:' } } });
const { service, store } = localService({ db: values.db, log: (text) => console.error(text) });
const desk = localDesk(service);
const env = { ITO_BUG_REPORT_ADMIN_TOKEN: process.env.ITO_BUG_REPORT_ADMIN_TOKEN };

const server = createServer(async (incoming, outgoing) => {
  try {
    const chunks = [];
    for await (const chunk of incoming) chunks.push(chunk);
    const bodiless = incoming.method === 'GET' || incoming.method === 'HEAD';
    const request = new Request(`http://${incoming.headers.host}${incoming.url}`, {
      method: incoming.method,
      headers: Object.entries(incoming.headers).map(([name, value]) => [name, String(value)]),
      body: bodiless ? undefined : Buffer.concat(chunks),
    });
    const { pathname } = new URL(request.url);
    const answer = isAdminPath(pathname) ? await handleAdmin(request, env, desk) : await handlePublic(request, env, desk);
    outgoing.writeHead(answer.status, Object.fromEntries(answer.headers));
    outgoing.end(Buffer.from(await answer.arrayBuffer()));
  } catch (error) {
    console.error(error);
    outgoing.writeHead(500).end();
  }
});

server.listen(Number(values.port), '127.0.0.1', () => console.log(`listening on http://127.0.0.1:${server.address().port}`));

process.stdin.resume();
process.stdin.on('end', () => {
  server.close();
  server.closeAllConnections();
  store.close();
  process.exit(0);
});
