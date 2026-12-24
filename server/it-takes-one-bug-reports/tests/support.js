import { randomBytes } from 'node:crypto';
import { readFileSync } from 'node:fs';

import { localDesk, localService } from '../local/host.js';
import { handleAdmin, resetAdminLimits } from '../src/admin.js';
import { handlePublic } from '../src/api.js';

export const TOKEN = 'synthetic-admin-token-for-tests-only';
export const FIXTURE = JSON.parse(readFileSync(new URL('./fixtures/request.json', import.meta.url), 'utf8'));
const HOUR = 3600 * 1000;

export const secret = () => randomBytes(32).toString('hex');

export function minidump(size = 128) {
  const bytes = new Uint8Array(size).fill(7);
  bytes.set([0x4d, 0x44, 0x4d, 0x50]);
  return bytes;
}

export function frame(data, header = [0x44, 0x49, 1, 1]) {
  return Uint8Array.from([...header, ...data]);
}

// A service in memory with a clock of its own, spoken to through the real request handlers.
export function bench(options = {}) {
  resetAdminLimits();
  let time = options.start ?? 1_800_000_000_000;
  const { service, store } = localService({ now: () => time, ...options });
  const desk = localDesk(service);
  const env = { ITO_BUG_REPORT_ADMIN_TOKEN: TOKEN };
  const self = {
    service,
    store,
    desk,
    env,
    now: () => time,
    pass: (ms) => { time += ms; },
    async post(path, body, { ip = '203.0.113.10', headers = {}, raw = false } = {}) {
      const request = new Request(`https://reports.example${path}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'CF-Connecting-IP': ip, ...headers },
        body: raw ? body : JSON.stringify(body),
      });
      const response = await handlePublic(request, env, desk);
      return { status: response.status, headers: response.headers, body: await response.json() };
    },
    async file(overrides = {}, options = {}) {
      const sent = { ...FIXTURE, client_id: secret(), request_key: secret(), receipt: secret(), ...overrides };
      const answer = await self.post('/v1/reports', sent, options);
      return { ...answer, sent, claim: { ticket: answer.body.ticket, receipt: sent.receipt } };
    },
    // Enough apart that no quota is met.
    async fileMany(count, overrides = () => ({})) {
      const claims = [];
      for (let i = 0; i < count; i++) {
        time += HOUR;
        const filed = await self.file(overrides(i), { ip: `198.51.100.${i % 200}` });
        if (filed.status !== 201) throw new Error(`report ${i}: ${filed.status} ${JSON.stringify(filed.body)}`);
        claims.push(filed.claim);
      }
      return claims;
    },
    chunk(claim, offset, data, header) {
      return self.post('/v1/reports/dump/chunk', frame(data, header), {
        raw: true,
        headers: { 'Content-Type': 'application/octet-stream', 'X-ITO-Ticket': claim.ticket, 'X-ITO-Receipt': claim.receipt, 'X-ITO-Dump-Offset': String(offset) },
      });
    },
    async admin(path, { method = 'GET', token = TOKEN, body, headers = {}, ip = '203.0.113.20', environment = env } = {}) {
      const request = new Request(`https://reports.example${path}`, {
        method,
        headers: { 'CF-Connecting-IP': ip, ...(token ? { Authorization: `Bearer ${token}` } : {}), ...headers },
        body: body === undefined ? undefined : typeof body === 'string' ? body : JSON.stringify(body),
      });
      const response = await handleAdmin(request, environment, desk, () => {}, time);
      const bytes = new Uint8Array(await response.arrayBuffer());
      const text = new TextDecoder().decode(bytes);
      const json = (response.headers.get('Content-Type') ?? '').startsWith('application/json') ? JSON.parse(text) : null;
      return { status: response.status, headers: response.headers, bytes, text, body: json };
    },
    setStatus: (ticket, status, player_message = '', fixed_version = '') =>
      self.admin(`/admin/api/reports/${ticket}/status`, { method: 'POST', body: { status, player_message, fixed_version } }),
    rows: (table) => store.get(`SELECT COUNT(*) AS n FROM ${table}`).n,
  };
  return self;
}
