// node --test infra/n8n/backup-freshness-b2.test.mjs
// Dry runs of the Evaluate Code node in backup-freshness-b2.json: stale, tiny, failed-test and healthy cases.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

const wf = JSON.parse(readFileSync(new URL('./backup-freshness-b2.json', import.meta.url), 'utf8'));
const NOW = Date.parse('2026-12-12T04:00:00Z');
const hoursAgo = (h) => new Date(NOW - h * 3600e3).toISOString();

function evaluate(hb, rt) {
  const node = wf.nodes.find((n) => n.name === 'Evaluate');
  const RealDate = Date;
  class FakeDate extends RealDate { constructor(...a) { super(...(a.length ? a : [NOW])); } static now() { return NOW; } }
  const ctx = {
    $: (n) => ({ first: () => ({ json: n === 'Fetch Backup Heartbeat' ? hb : rt }) }),
    Date: FakeDate, Math, Number, String, isNaN,
  };
  const out = new vm.Script(`(function(){${node.parameters.jsCode}})()`).runInContext(vm.createContext(ctx));
  return JSON.parse(JSON.stringify(out.map((i) => i.json)));
}
const goodHb = { finished_utc: hoursAgo(2), bytes: 1500000 };
const goodRt = { status: 'pass', finished_utc: hoursAgo(30) };

test('ships inactive, Lusaka time, no inline secrets, credentials are placeholders', () => {
  assert.equal(wf.active, false);
  assert.equal(wf.settings.timezone, 'Africa/Lusaka');
  const raw = JSON.stringify(wf);
  assert.ok(!/Bearer\s+[A-Za-z0-9]{20,}|re_[A-Za-z0-9]{20,}|@gmail\.com/.test(raw));
  assert.ok(wf.nodes.every((n) => !n.credentials || Object.values(n.credentials).every((c) => c.id === 'REPLACE_WITH_CREDENTIAL_ID')));
  assert.ok(wf.nodes.filter((n) => n.type.endsWith('httpRequest') && n.name !== 'Email Both Operators').every((n) => n.onError === 'continueRegularOutput'));
});

test('healthy: no alerts', () => {
  assert.deepEqual(evaluate(goodHb, goodRt), []);
});

test('backup older than 26 hours is P0', () => {
  const a = evaluate({ ...goodHb, finished_utc: hoursAgo(27) }, goodRt);
  assert.equal(a.length, 1);
  assert.equal(a[0].severity, 'P0');
  assert.equal(a[0].category, 'backup_b2_stale');
});

test('exactly 26 hours is still fine; 25h59 ok', () => {
  assert.deepEqual(evaluate({ ...goodHb, finished_utc: hoursAgo(26) }, goodRt), []);
});

test('unreadable heartbeat (B2 error item) is P0', () => {
  const a = evaluate({ error: { message: '404' } }, goodRt);
  assert.equal(a[0].category, 'backup_b2_unreadable');
  assert.equal(a[0].severity, 'P0');
});

test('tiny dump is P0 even when fresh', () => {
  const a = evaluate({ ...goodHb, bytes: 900 }, goodRt);
  assert.equal(a[0].category, 'backup_b2_tiny');
});

test('failed test restore is P0 with detail, trimmed', () => {
  const a = evaluate(goodHb, { status: 'fail', detail: 'x'.repeat(500), finished_utc: hoursAgo(5) });
  assert.equal(a[0].category, 'restore_test_failed');
  assert.ok(a[0].summary.length < 300);
});

test('passing test older than 8 days is P1; missing result is P1', () => {
  const stale = evaluate(goodHb, { status: 'pass', finished_utc: hoursAgo(24 * 9) });
  assert.equal(stale[0].category, 'restore_test_stale');
  assert.equal(stale[0].severity, 'P1');
  const missing = evaluate(goodHb, { error: { message: '404' } });
  assert.equal(missing[0].category, 'restore_test_unreadable');
});

test('both bad: two alerts, backup first', () => {
  const a = evaluate({ error: {} }, { status: 'fail', detail: 'x', finished_utc: hoursAgo(1) });
  assert.deepEqual(a.map((x) => x.category), ['backup_b2_unreadable', 'restore_test_failed']);
});
