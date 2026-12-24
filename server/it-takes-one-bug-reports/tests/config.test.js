import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import test from 'node:test';

const ROOT = new URL('../', import.meta.url);
const read = (path) => readFileSync(new URL(path, ROOT), 'utf8');
const SOURCES = readdirSync(new URL('src/', ROOT)).map((name) => read(`src/${name}`)).join('\n');

test('the service is its own Worker, Durable Object and database', () => {
  const config = read('wrangler.toml');
  assert.match(config, /^name = "it-takes-one-bug-report"$/m);
  assert.match(config, /class_name = "ItTakesOneReportDesk"/);
  assert.match(config, /new_sqlite_classes = \["ItTakesOneReportDesk"\]/);
  assert.match(config, /name = "REPORTS"/);
  assert.deepEqual([...config.matchAll(/namespace_id = "([^"]+)"/g)].map((match) => match[1]), ['7301']);
  assert.doesNotMatch(config, /TOKEN|secret/i);
  assert.match(SOURCES, /export class ItTakesOneReportDesk extends DurableObject/);
});

test('only its own bindings and secret are read', () => {
  const names = new Set([...SOURCES.matchAll(/env\.([A-Z0-9_]+)/g)].map((match) => match[1]));
  assert.deepEqual([...names].sort(), ['ITO_BUG_REPORT_ADMIN_TOKEN', 'REPORTS', 'REPORT_LIMITER']);
  assert.doesNotMatch(SOURCES, /WebSocket|lobby|matchmaking|relay|telemetry/i);
});

test('the Worker hands every call of the API to the desk with all its arguments', () => {
  const worker = read('src/worker.js');
  const methods = [...worker.matchAll(/^ {2}(\w+)\(([^)]*)\) \{\n {4}return this\.service\.\w+\(([^\n]*)\);$/gm)];
  assert.equal(methods.length, 13);
  for (const [, name, given, passed] of methods) assert.equal(passed.replace('new Uint8Array(frameBytes)', 'frameBytes'), given, name);
});
