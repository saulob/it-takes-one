import assert from 'node:assert/strict';
import test from 'node:test';

import { REPORT } from '../src/reports.js';
import { FIXTURE, bench, minidump, secret } from './support.js';

test('a report is filed, read back by its sender and starts as new', async () => {
  const t = bench();
  const filed = await t.file();
  assert.equal(filed.status, 201);
  assert.match(filed.body.ticket, /^ITB-[A-HJ-NP-Z2-9]{6}$/);
  assert.equal(filed.body.submitted_at, t.now());
  assert.equal(filed.body.dump, undefined);
  const read = await t.post('/v1/reports/read', filed.claim);
  for (const [field, value] of Object.entries(FIXTURE)) assert.equal(read.body.report[field], value, field);
  const status = await t.post('/v1/reports/status', { reports: [filed.claim] });
  assert.deepEqual(status.body.reports, [{ ticket: filed.claim.ticket, status: 'new', status_updated_at: t.now() }]);
});

test('Unicode, line breaks and the full length of a description are kept', async () => {
  const t = bench();
  const description = `Não consigo passar:\n${'é🦊'.repeat(240)}`;
  assert.equal(Array.from(description).length, 500);
  const filed = await t.file({ description });
  assert.equal(filed.status, 201);
  assert.equal((await t.post('/v1/reports/read', filed.claim)).body.report.description, description);
});

test('what is not a valid report is refused before anything is stored', async () => {
  const t = bench();
  const bad = [
    [{ unknown_field: 'x' }, 400], [{ log_file: 'other.log' }, 400], [{ log_file: '..\\it_takes_one_001.log' }, 400],
    [{ description: '' }, 400], [{ description: '   short   ' }, 400], [{ description: 'x'.repeat(501) }, 413], [{ description: 7 }, 400],
    [{ log_text: ' ' }, 400], [{ log_text: 'x'.repeat(REPORT.logBytes + 1) }, 413], [{ log_text: 'a\u0000b' }, 400], [{ log_text: 'a\r\nb' }, 400],
    [{ log_clipped: 'maybe' }, 400], [{ problem_type: 'rude' }, 400], [{ f5_report: 'ITO-1' }, 400], [{ launcher_version: '' }, 400],
    [{ receipt: 'abc' }, 400], [{ request_key: undefined }, 400], [{ client_id: 'A'.repeat(64) }, 400], [{ chapter: 'x'.repeat(97) }, 413],
    [{ dump_bytes: 100 }, 400], [{ dump_file: 'it_takes_one_041.dmp', dump_bytes: 100 }, 400],
    [{ dump_file: 'it_takes_one_042.dmp', dump_bytes: 8 }, 400], [{ dump_file: 'it_takes_one_042.dmp', dump_bytes: REPORT.dumpBytes + 1 }, 413],
  ];
  for (const [index, [overrides, status]] of bad.entries()) {
    const answer = await t.file(overrides, { ip: `203.0.113.${100 + index}` });
    assert.equal(answer.status, status, JSON.stringify(overrides).slice(0, 80));
    assert.ok(['bad_request', 'too_large'].includes(answer.body.error));
  }
  assert.equal(t.rows('reports'), 0);
  assert.equal(t.rows('report_quota'), 0);
});

test('bodies, types, methods and paths outside the contract are refused', async () => {
  const t = bench();
  const raw = (body, headers) => t.post('/v1/reports', body, { raw: true, headers });
  assert.equal((await raw('{', {})).status, 400);
  assert.equal((await raw('[]', {})).status, 400);
  assert.equal((await raw(new Uint8Array([0x22, 0xff, 0x22]), {})).status, 400);
  assert.equal((await raw(`"${'x'.repeat(REPORT.frameChars)}"`, {})).status, 413);
  assert.equal((await raw('{}', { 'Content-Type': 'text/plain' })).status, 415);
  assert.equal((await t.post('/v1/other', {})).status, 404);
  const { handlePublic } = await import('../src/api.js');
  const get = await handlePublic(new Request('https://reports.example/v1/reports'), t.env, t.desk);
  assert.equal(get.status, 405);
  assert.equal(get.headers.get('Allow'), 'POST');
  const health = await handlePublic(new Request('https://reports.example/health'), t.env, t.desk);
  assert.deepEqual(await health.json(), { service: 'it-takes-one-bug-report', protocol: 1, status: 'ok' });
});

test('a repeated request returns the report already filed', async () => {
  const t = bench();
  const first = await t.file();
  t.pass(1000);
  const again = await t.post('/v1/reports', first.sent);
  assert.equal(again.status, 200);
  assert.equal(again.body.ticket, first.body.ticket);
  assert.equal(again.body.submitted_at, first.body.submitted_at);
  assert.equal(again.body.duplicate, true);
  assert.equal(t.rows('reports'), 1);
  assert.equal(t.rows('report_quota'), 1);
});

test('a repeated request after the hourly limit still finds its report', async () => {
  const t = bench();
  const client_id = secret();
  await t.file({ client_id });
  const second = await t.file({ client_id });
  assert.equal((await t.file({ client_id })).status, 429);
  assert.equal((await t.post('/v1/reports', second.sent)).body.ticket, second.body.ticket);
});

test('a request whose answer was lost is found again with its own receipt only', async () => {
  const t = bench();
  const { sent, body } = await t.file();
  const asked = { request_key: sent.request_key, receipt: sent.receipt };
  assert.deepEqual((await t.post('/v1/reports/find', asked)).body, { ticket: body.ticket, submitted_at: body.submitted_at });
  assert.equal((await t.post('/v1/reports/find', { ...asked, receipt: secret() })).status, 404);
  assert.equal((await t.post('/v1/reports/find', { ...asked, request_key: secret() })).status, 404);
  assert.equal((await t.post('/v1/reports/find', { ...asked, extra: 1 })).status, 400);
  assert.equal(t.rows('reports'), 1);
});

test('identical requests at the same time file one report', async () => {
  const t = bench();
  const sent = { ...FIXTURE, client_id: secret(), request_key: secret(), receipt: secret() };
  const answers = await Promise.all(Array.from({ length: 5 }, () => t.post('/v1/reports', sent)));
  assert.equal(new Set(answers.map((a) => a.body.ticket)).size, 1);
  assert.equal(t.rows('reports'), 1);
});

test('different reports at the same time each get their own id', async () => {
  const t = bench();
  const answers = await Promise.all(Array.from({ length: 12 }, (_, i) => t.file({}, { ip: `198.51.100.${i}` })));
  assert.ok(answers.every((a) => a.status === 201));
  assert.equal(new Set(answers.map((a) => a.body.ticket)).size, 12);
});

test('the player answers a status once and the answer belongs to that status', async () => {
  const t = bench();
  const { claim } = await t.file();
  const early = await t.post('/v1/reports/feedback', { ...claim, revision: t.now(), result: 'fixed' });
  assert.equal(early.body.error, 'stale_request');
  t.pass(5000);
  const { body: changed } = await t.setStatus(claim.ticket, 'awaiting_player_test', 'Please try 0.2.0.');
  const asked = (await t.post('/v1/reports/status', { reports: [claim] })).body.reports[0];
  assert.equal(asked.player_message, 'Please try 0.2.0.');
  assert.equal(asked.test_feedback, 'pending');
  const answer = { ...claim, revision: changed.status_updated_at, result: 'not_fixed', launcher_version: '0.2.0', game_build: 'Steam build 1' };
  assert.equal((await t.post('/v1/reports/feedback', answer)).body.test_feedback, 'not_fixed');
  assert.equal((await t.post('/v1/reports/feedback', answer)).status, 200);
  assert.equal((await t.post('/v1/reports/feedback', { ...answer, result: 'fixed' })).body.error, 'already_answered');
  t.pass(5000);
  await t.setStatus(claim.ticket, 'awaiting_player_test', 'And with 0.2.1?');
  assert.equal((await t.post('/v1/reports/status', { reports: [claim] })).body.reports[0].test_feedback, 'pending');
  assert.equal((await t.post('/v1/reports/feedback', answer)).body.error, 'stale_request');
});

test('a fixed report tells its version', async () => {
  const t = bench();
  const { claim } = await t.file();
  await t.setStatus(claim.ticket, 'fixed', '', '0.2.0');
  const [state] = (await t.post('/v1/reports/status', { reports: [claim] })).body.reports;
  assert.equal(state.status, 'fixed');
  assert.equal(state.fixed_version, '0.2.0');
});

test('a crash dump goes up in pieces, resumes and is complete only at the end', async () => {
  const t = bench();
  const dump = minidump(200);
  const { claim, body } = await t.file({ dump_file: 'it_takes_one_042.dmp', dump_bytes: dump.length });
  assert.equal(body.dump, 'expected');
  assert.equal((await t.chunk(claim, 0, dump.subarray(0, 90))).body.stored, 90);
  assert.equal((await t.post('/v1/reports/dump/end', claim)).body.error, 'dump_incomplete');
  const resumed = await t.post('/v1/reports/dump/start', claim);
  assert.deepEqual(resumed.body, { stored: 90, bytes: 200, complete: false });
  const repeated = await t.chunk(claim, 0, dump.subarray(0, 90));
  assert.equal(repeated.status, 400);
  assert.equal(repeated.body.stored, 90);
  assert.equal((await t.chunk(claim, 90, dump.subarray(90))).body.stored, 200);
  assert.equal((await t.post('/v1/reports/dump/end', claim)).body.complete, true);
  assert.deepEqual((await t.desk.reportDump(claim.ticket)).bytes, dump);
  assert.equal((await t.chunk(claim, 0, dump)).body.stored, 200);
});

test('what is not a crash dump of the report is refused', async () => {
  const t = bench();
  const { claim } = await t.file({ dump_file: 'it_takes_one_042.dmp', dump_bytes: 100 });
  assert.equal((await t.chunk(claim, 0, new Uint8Array(50).fill(65))).body.detail, 'not a minidump');
  assert.equal((await t.chunk(claim, 0, minidump(50), [0x44, 0x49, 2, 1])).status, 400);
  assert.equal((await t.chunk(claim, 0, minidump(101))).status, 413);
  assert.equal((await t.chunk(claim, 0, minidump(REPORT.dumpChunkBytes + 1))).status, 413);
  assert.equal((await t.chunk({ ...claim, receipt: secret() }, 0, minidump(50))).status, 404);
  const plain = await t.file({}, { ip: '203.0.113.50' });
  assert.equal((await t.post('/v1/reports/dump/start', plain.claim)).status, 400);
  assert.equal(t.rows('report_dump_chunks'), 0);
});
