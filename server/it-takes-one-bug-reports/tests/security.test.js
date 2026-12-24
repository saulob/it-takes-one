import assert from 'node:assert/strict';
import test from 'node:test';

import { PROTECTION, RateLimiter, edgeAllows, ipGroup } from '../src/limits.js';
import { bench, secret } from './support.js';

const HOUR = 3600 * 1000;

test('a report opens only with its own receipt', async () => {
  const t = bench();
  const mine = await t.file();
  const other = await t.file({}, { ip: '203.0.113.11' });
  const stolen = { ticket: other.claim.ticket, receipt: mine.claim.receipt };
  assert.equal((await t.post('/v1/reports/read', stolen)).status, 404);
  assert.deepEqual((await t.post('/v1/reports/status', { reports: [stolen] })).body.reports, []);
  assert.equal((await t.post('/v1/reports/feedback', { ...stolen, revision: 1, result: 'fixed' })).status, 404);
  assert.equal((await t.post('/v1/reports/dump/start', stolen)).status, 404);
  assert.equal((await t.post('/v1/reports/read', { ticket: other.claim.ticket })).status, 400);
});

test('a request key does not open a report without its receipt', async () => {
  const t = bench();
  const mine = await t.file();
  const answer = await t.post('/v1/reports', { ...mine.sent, receipt: secret() });
  assert.equal(answer.status, 400);
  assert.equal(answer.body.ticket, undefined);
});

test('web pages cannot use the public API', async () => {
  const t = bench();
  for (const path of ['/v1/reports', '/v1/reports/status', '/v1/reports/dump/chunk']) {
    assert.equal((await t.post(path, {}, { headers: { Origin: 'https://elsewhere.example' } })).status, 403, path);
  }
});

test('one launcher sends two reports an hour and ten a day', async () => {
  const t = bench();
  const client_id = secret();
  const codes = [];
  for (let i = 0; i < 3; i++) codes.push((await t.file({ client_id }, { ip: `198.51.100.${i}` })).body.error);
  assert.deepEqual(codes, [undefined, undefined, 'report_hourly_limit']);
  for (let i = 0; i < 8; i++) {
    t.pass(HOUR + 1);
    assert.equal((await t.file({ client_id }, { ip: `198.51.100.${10 + i}` })).status, 201);
  }
  t.pass(HOUR + 1);
  const refused = await t.file({ client_id }, { ip: '198.51.100.30' });
  assert.equal(refused.body.error, 'report_daily_limit');
  assert.equal(refused.headers.get('Retry-After'), '60');
  t.pass(24 * HOUR);
  assert.equal((await t.file({ client_id }, { ip: '198.51.100.31' })).status, 201);
});

test('one address cannot flood the service, nor use up everyone\'s share', async () => {
  const t = bench();
  const statuses = [];
  for (let i = 0; i < PROTECTION.submitAll.burst + 5; i++) statuses.push((await t.file()).status);
  assert.equal(statuses.filter((s) => s === 201).length, PROTECTION.submitAddress.burst);
  assert.equal((await t.file({}, { ip: '203.0.113.99' })).status, 201);
  for (let i = 0; i < PROTECTION.readAddress.burst; i++) await t.post('/v1/reports/read', { ticket: 'ITB-AAAAAA', receipt: secret() });
  assert.equal((await t.post('/v1/reports/read', { ticket: 'ITB-AAAAAA', receipt: secret() })).status, 429);
});

test('the edge limiter is asked, and its failure does not stop reports', async () => {
  const t = bench();
  const keys = [];
  t.env.REPORT_LIMITER = { limit: async ({ key }) => { keys.push(key); return { success: false }; } };
  assert.equal((await t.file()).status, 429);
  assert.deepEqual(keys, ['203.0.113.10']);
  assert.equal(await edgeAllows({ limit: async () => { throw new Error('down'); } }, 'x'), true);
  assert.equal(await edgeAllows(undefined, 'x'), true);
});

test('the limiter refills with time and forgets idle keys', () => {
  const limiter = new RateLimiter({ burst: 2, perSecond: 1 }, 2);
  assert.deepEqual([limiter.take('a', 0), limiter.take('a', 0), limiter.take('a', 0)], [true, true, false]);
  assert.equal(limiter.take('a', 1000), true);
  limiter.take('b', 1000);
  limiter.take('c', 1000);
  assert.ok(limiter.buckets.size <= 2);
  assert.equal(ipGroup('2001:db8:0:1::5'), ipGroup('2001:0db8:0000:0001:ffff::1'));
});

test('an error inside the desk tells the client nothing about it', async () => {
  const t = bench();
  t.desk.file = async () => { throw new Error('SQLITE_CORRUPT at C:\\secret'); };
  const answer = await t.file();
  assert.equal(answer.status, 502);
  assert.deepEqual(answer.body, { error: 'unavailable' });
});
