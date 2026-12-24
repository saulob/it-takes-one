import assert from 'node:assert/strict';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';

import { REPORT } from '../src/reports.js';
import { bench, minidump } from './support.js';

const DAY = 24 * 3600 * 1000;

test('the newest 500 reports are kept, with no dump left behind', async () => {
  const t = bench();
  const [first] = await t.fileMany(1, () => ({ dump_file: 'it_takes_one_042.dmp', dump_bytes: 64 }));
  await t.chunk(first, 0, minidump(64));
  await t.post('/v1/reports/dump/end', first);
  assert.equal(t.rows('report_dump_chunks'), 1);
  await t.fileMany(REPORT.kept);
  assert.equal(t.rows('reports'), REPORT.kept);
  assert.equal(t.rows('report_dumps'), 0);
  assert.equal(t.rows('report_dump_chunks'), 0);
  assert.equal((await t.post('/v1/reports/read', first)).status, 404);
  assert.equal((await t.post('/v1/reports/status', { reports: [first] })).body.reports.length, 1);
});

test('an upload never finished is dropped after a day and its report stays', async () => {
  const t = bench();
  const { claim } = await t.file({ dump_file: 'it_takes_one_042.dmp', dump_bytes: 100 });
  await t.chunk(claim, 0, minidump(50));
  t.pass(REPORT.dumpPendingMs + 1);
  await t.file({}, { ip: '203.0.113.60' });
  assert.equal(t.rows('report_dumps'), 0);
  assert.equal(t.rows('report_dump_chunks'), 0);
  assert.equal((await t.post('/v1/reports/read', claim)).status, 200);
  assert.equal((await t.post('/v1/reports/dump/start', claim)).status, 400);
});

test('deleting a report removes all of it', async () => {
  const t = bench();
  const { claim, sent } = await t.file({ dump_file: 'it_takes_one_042.dmp', dump_bytes: 64 });
  await t.chunk(claim, 0, minidump(64));
  await t.post('/v1/reports/dump/end', claim);
  assert.equal(await t.desk.deleteReport(claim.ticket), true);
  for (const table of ['reports', 'report_tracking', 'report_dumps', 'report_dump_chunks']) assert.equal(t.rows(table), 0, table);
  assert.equal((await t.post('/v1/reports/read', claim)).status, 404);
  assert.deepEqual((await t.post('/v1/reports/status', { reports: [claim] })).body.reports, []);
  assert.equal(await t.desk.deleteReport(claim.ticket), false);
  assert.ok(sent.receipt);
});

test('the sender is stored only as salted hashes, forgotten after a day', async () => {
  const t = bench();
  const { sent } = await t.file({}, { ip: '203.0.113.77' });
  const everything = JSON.stringify(['reports', 'report_quota', 'report_tracking', 'service_meta'].map((table) => t.store.all(`SELECT * FROM ${table}`)));
  for (const secret of ['203.0.113.77', sent.receipt, sent.request_key, sent.client_id]) assert.ok(!everything.includes(secret));
  t.pass(DAY + 1);
  await t.file({}, { ip: '203.0.113.78' });
  assert.equal(t.rows('report_quota'), 1);
});

test('reports, status and answers outlive a restart', async (context) => {
  const folder = mkdtempSync(join(tmpdir(), 'ito-worker-'));
  context.after(() => rmSync(folder, { recursive: true }));
  const db = join(folder, 'reports.sqlite');
  const before = bench({ db });
  const { claim, sent } = await before.file();
  const { body } = await before.setStatus(claim.ticket, 'awaiting_player_test', 'Try again');
  await before.post('/v1/reports/feedback', { ...claim, revision: body.status_updated_at, result: 'not_fixed' });
  before.store.close();
  const after = bench({ db });
  const [state] = (await after.post('/v1/reports/status', { reports: [claim] })).body.reports;
  assert.equal(state.test_feedback, 'not_fixed');
  assert.equal((await after.post('/v1/reports', sent)).body.ticket, claim.ticket);
  after.store.close();
});

test('a column added later is given to the tables already there', async () => {
  const t = bench();
  await t.file();
  t.store.run('ALTER TABLE reports DROP COLUMN window_state');
  const { ReportDesk } = await import('../src/reports.js');
  assert.equal(new ReportDesk(t.store, 'salt').list().reports.length, 1);
  assert.ok(t.store.all('PRAGMA table_info(reports)').some((column) => column.name === 'window_state'));
});
