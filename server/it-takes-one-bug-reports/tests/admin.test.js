import assert from 'node:assert/strict';
import test from 'node:test';

import { ADMIN_HTML, ADMIN_JS } from '../src/admin_page.js';
import { FIXTURE, TOKEN, bench, minidump } from './support.js';

const API_PATHS = ['/admin/api/reports', '/admin/api/stats', '/admin/api/reports/ITB-AAAAAA', '/admin/api/reports/ITB-AAAAAA/log', '/admin/api/reports/ITB-AAAAAA/dump'];

test('nothing is told without the token', async () => {
  const t = bench();
  const { claim } = await t.file();
  for (const path of [...API_PATHS, `/admin/api/reports/${claim.ticket}`]) {
    for (const token of ['', 'wrong', `${TOKEN}x`]) {
      const answer = await t.admin(path, { token, ip: `198.51.100.${Math.floor(Math.random() * 250)}` });
      assert.equal(answer.status, 401, path);
      assert.ok(!answer.text.includes(claim.ticket));
    }
  }
  assert.equal((await t.admin(`/admin/api/reports/${claim.ticket}`, { method: 'DELETE', token: 'wrong' })).status, 401);
  assert.equal(t.rows('reports'), 1);
});

test('without a configured token, or with a short one, the dashboard stays shut', async () => {
  const t = bench();
  assert.equal((await t.admin('/admin/api/reports', { environment: {} })).status, 503);
  assert.equal((await t.admin('/admin/api/reports', { environment: { ITO_BUG_REPORT_ADMIN_TOKEN: 'short' }, token: 'short' })).status, 503);
});

test('guessing the token is slowed down', async () => {
  const t = bench();
  for (let i = 0; i < 10; i++) assert.equal((await t.admin('/admin/api/reports', { token: 'wrong' })).status, 401);
  assert.equal((await t.admin('/admin/api/reports')).status, 429);
  assert.equal((await t.admin('/admin/api/reports', { ip: '203.0.113.21' })).status, 200);
  t.pass(60_000);
  assert.equal((await t.admin('/admin/api/reports')).status, 200);
});

test('the token is not taken from the address, and another site is refused', async () => {
  const t = bench();
  assert.equal((await t.admin(`/admin/api/reports?token=${TOKEN}`, { token: '' })).status, 401);
  assert.equal((await t.admin('/admin/api/reports', { headers: { Origin: 'https://elsewhere.example' } })).status, 403);
});

test('list, details, log and dump', async () => {
  const t = bench();
  const dump = minidump(64);
  const { claim } = await t.file({ dump_file: 'it_takes_one_042.dmp', dump_bytes: 64, crash: 'EXCEPTION_ACCESS_VIOLATION' });
  const waiting = await t.admin(`/admin/api/reports/${claim.ticket}/dump`);
  assert.equal(waiting.status, 404);
  await t.chunk(claim, 0, dump);
  await t.post('/v1/reports/dump/end', claim);
  const { body } = await t.admin('/admin/api/reports');
  assert.equal(body.reports[0].ticket, claim.ticket);
  assert.equal(body.reports[0].description, FIXTURE.description);
  assert.equal(body.reports[0].crashed, 1);
  assert.equal(body.reports[0].dump_status, 'stored');
  assert.equal(body.reports[0].log_text, undefined);
  const detail = (await t.admin(`/admin/api/reports/${claim.ticket}`)).body;
  assert.equal(detail.checkpoint, FIXTURE.checkpoint);
  assert.ok(!JSON.stringify(detail).includes('receipt'));
  const log = await t.admin(`/admin/api/reports/${claim.ticket}/log`);
  assert.equal(log.text, FIXTURE.log_text);
  assert.equal(log.headers.get('Content-Disposition'), `attachment; filename="${claim.ticket}-it_takes_one_042.log"`);
  const file = await t.admin(`/admin/api/reports/${claim.ticket}/dump`);
  assert.deepEqual(file.bytes, dump);
  assert.equal(file.headers.get('Content-Disposition'), `attachment; filename="${claim.ticket}-it_takes_one_042.dmp"`);
});

test('a status is checked, saved and reaches the player', async () => {
  const t = bench();
  const { claim } = await t.file();
  assert.equal((await t.setStatus(claim.ticket, 'done')).status, 400);
  assert.equal((await t.setStatus(claim.ticket, 'fixed', '', 'v 1')).status, 400);
  assert.equal((await t.setStatus(claim.ticket, 'new', 'x'.repeat(501))).status, 400);
  assert.equal((await t.admin(`/admin/api/reports/${claim.ticket}/status`, { method: 'POST', body: 'x'.repeat(5000) })).status, 413);
  assert.equal((await t.setStatus('ITB-AAAAAA', 'closed')).status, 404);
  assert.equal((await t.setStatus(claim.ticket, 'investigating', 'Looking into it: não é você ✔')).body.status, 'investigating');
  const [state] = (await t.post('/v1/reports/status', { reports: [claim] })).body.reports;
  assert.equal(state.player_message, 'Looking into it: não é você ✔');
});

test('the player\'s answer is shown with the version it was given on', async () => {
  const t = bench();
  const { claim } = await t.file();
  const { body } = await t.setStatus(claim.ticket, 'awaiting_player_test');
  await t.post('/v1/reports/feedback', { ...claim, revision: body.status_updated_at, result: 'not_fixed', launcher_version: '0.2.0' });
  const detail = (await t.admin(`/admin/api/reports/${claim.ticket}`)).body;
  assert.equal(detail.player_feedback, 'not_fixed');
  assert.equal(detail.player_feedback_launcher_version, '0.2.0');
  assert.equal((await t.admin('/admin/api/stats')).body.still_happening, 1);
});

test('delete answers once and is gone', async () => {
  const t = bench();
  const { claim } = await t.file();
  assert.deepEqual((await t.admin(`/admin/api/reports/${claim.ticket}`, { method: 'DELETE' })).body, { deleted: claim.ticket });
  assert.equal((await t.admin(`/admin/api/reports/${claim.ticket}`, { method: 'DELETE' })).status, 404);
  assert.equal((await t.admin('/admin/api/reports/..%2f', { method: 'DELETE' })).status, 400);
});

test('the counts follow the stored reports', async () => {
  const t = bench();
  const [first, second, third, fourth] = await t.fileMany(4, (i) => [
    { problem_type: 'script_cache', chapter: '' }, { problem_type: 'crash', crash: 'x' }, { problem_type: 'puzzle' }, { problem_type: 'black_screen', mod_version: '0.2.0' },
  ][i]);
  await t.setStatus(first.ticket, 'investigating');
  await t.setStatus(second.ticket, 'fixed');
  await t.setStatus(third.ticket, 'awaiting_player_test');
  const { body: stats } = await t.admin('/admin/api/stats');
  assert.deepEqual([stats.total, stats.new, stats.investigating, stats.resolved, stats.awaiting_feedback, stats.with_crash, stats.startup, stats.script_cache],
    [4, 1, 1, 1, 1, 1, 2, 1]);
  assert.deepEqual(stats.by_mod_version, [{ value: '0.1.0', count: 3 }, { value: '0.2.0', count: 1 }]);
  assert.deepEqual(stats.by_chapter, [{ value: 'The Shed', count: 3 }, { value: 'unknown', count: 1 }]);
  await t.desk.deleteReport(fourth.ticket);
  assert.equal((await t.admin('/admin/api/stats')).body.total, 3);
});

test('the page holds no data, runs no text as markup and loads nothing from elsewhere', async () => {
  const t = bench();
  const page = await t.admin('/admin', { token: '' });
  assert.equal(page.status, 200);
  assert.match(page.headers.get('Content-Security-Policy'), /default-src 'none'; script-src 'self'; style-src 'self'/);
  assert.equal(page.headers.get('X-Frame-Options'), 'DENY');
  assert.ok(page.text.includes('It Takes One · Bug Reports Admin'));
  assert.doesNotMatch(ADMIN_HTML, /https?:|style=|onclick=|<script>/);
  assert.doesNotMatch(ADMIN_JS, /innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval\(|https?:/);
});

test('the number beside Overview says that it counts the new reports, not all of them', () => {
  const source = /function showNewCount\(\) \{[\s\S]*?\n  \}/.exec(ADMIN_JS)[0];
  const shown = (statuses) => {
    const badge = {};
    new Function('bugReports', '$', 'fmt', `${source}; showNewCount();`)(statuses.map((status) => ({ status })), () => badge, String);
    return badge;
  };
  assert.deepEqual(shown(['fixed']), { textContent: '0 new', className: 'tab-count', title: '0 reports with status New' });
  assert.deepEqual(shown(['new', 'fixed', 'new']), { textContent: '2 new', className: 'tab-count active', title: '2 reports with status New' });
  assert.equal(shown(['new']).title, '1 report with status New');
});
