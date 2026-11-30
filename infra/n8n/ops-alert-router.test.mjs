// node --test infra/n8n/ops-alert-router.test.mjs
// Contract tests for the money-job auto-recovery rule in the Ops alert router (King 30 Nov 2026).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

const wf = JSON.parse(readFileSync(new URL('./ops-alert-router.json', import.meta.url), 'utf8'));
const node = (name) => {
  const n = wf.nodes.find((x) => x.name === name);
  assert.ok(n, `missing node ${name}`);
  return n;
};
const next = (name, out = 0) => (wf.connections[name]?.main?.[out] ?? []).map((c) => c.node);

// Run a Code node with a minimal stand-in for n8n's $ helpers.
function runCode(name, byNode, input = []) {
  const $ = (n) => ({
    first: () => ({ json: (byNode[n] ?? [])[0] ?? {} }),
    all: () => (byNode[n] ?? []).map((json) => ({ json })),
  });
  const ctx = { $, $input: { all: () => input.map((json) => ({ json })) }, Date, Math, Number, String, Object, JSON };
  const fn = new vm.Script(`(function(){${node(name).parameters.jsCode}})()`);
  return vm.createContext(ctx) && fn.runInContext(vm.createContext(ctx));
}

const T0 = Date.parse('2026-11-30T10:17:00Z');
const money = (o = {}) => ({
  source: 'n8n_error_trigger', category: 'money_job_failure', severity: 'P0', workflow_id: 'wfPayment12345', workflow_name: 'Payment sweeper',
  node_name: 'Run sweeper', error_class: 'HTTP_503', execution_id: '900', incident_id: 'inc-test-000001', occurred_ms: T0, ...o,
});
const run = (id, offsetS, extra = {}) => ({ id: String(id), startedAt: new Date(T0 + offsetS * 1000).toISOString(), ...extra });
const evalRecovery = (ev, ok, err) =>
  runCode('Evaluate Recovery', { 'Apply Dedupe Window': [ev], 'Find Later Successes': ok, 'Find Later Errors': err })[0].json;

test('workflow ships inactive with the pinned shape', () => {
  assert.equal(wf.active, false);
  assert.equal(wf.settings.timezone, 'Africa/Lusaka');
});

test('P0 money failures branch into the recovery check; other P0 keep the 10 minute wait', () => {
  assert.deepEqual(next('P0?'), ['Money Job?']);
  assert.deepEqual(next('Money Job?', 0), ['Recovery Window']);
  assert.deepEqual(next('Recovery Window'), ['Wait for Recovery']);
  assert.deepEqual(next('Money Job?', 1), ['Wait 10 min for Ack']);
});

const windowFor = (name) => runCode('Recovery Window', { 'Apply Dedupe Window': [{ workflow_name: name }] })[0].json;

test('recovery window is one run interval plus 1 minute, and total time to escalation stays 10 minutes', () => {
  assert.equal(node('Wait for Recovery').parameters.unit, 'minutes');
  assert.match(node('Wait for Recovery').parameters.amount, /recovery_wait_min/);
  assert.equal(node('Wait Remaining Time for Ack').parameters.unit, 'minutes');
  assert.equal(node('Wait 10 min for Ack').parameters.amount, 10);
  for (const [name, mins] of [['Webhook Drain Tick', 2], ['Ticket Issue Tick', 2], ['Payment Sweeper Tick', 6], ['Event Cancellation Refund Jobs Tick', 6], ['Mystery job', 2]]) {
    const w = windowFor(name);
    assert.equal(w.recovery_wait_min, mins, name);
    assert.equal(w.recovery_wait_min + w.ack_wait_min, 10, name);
  }
});

test('slow jobs are capped so escalation is never delayed past 10 minutes', () => {
  for (const name of ['Vendor Payout Batch and Retry', 'Reconciliation Poller & Daily Report']) {
    const w = windowFor(name);
    assert.equal(w.recovery_wait_min, 8);
    assert.equal(w.ack_wait_min, 2);
  }
});

test('not recovered: falls through to the unchanged ack and escalation chain', () => {
  assert.deepEqual(next('Recovered?', 1), ['Wait Remaining Time for Ack']);
  assert.deepEqual(next('Wait Remaining Time for Ack'), ['Read Ack State']);
  assert.deepEqual(next('Read Ack State'), ['Still Unacknowledged?']);
  assert.deepEqual(next('Still Unacknowledged?'), ['Mark Escalated']);
  assert.deepEqual(next('Mark Escalated'), ['Escalate Email to Backup']);
});

test('recovered: marks incident, sends recovered note, never reaches escalation', () => {
  assert.deepEqual(next('Recovered?', 0), ['Mark Recovered']);
  assert.deepEqual(next('Mark Recovered'), ['Email Recovered Note']);
  assert.deepEqual(next('Email Recovered Note'), []);
  const reachable = new Set();
  const walk = (n) => { if (reachable.has(n)) return; reachable.add(n); Object.values(wf.connections[n]?.main ?? []).flat().forEach((c) => walk(c.node)); };
  walk('Mark Recovered');
  assert.ok(!reachable.has('Mark Escalated') && !reachable.has('Escalate Email to Backup'));
});

test('the first failure still emails immediately, before any recovery wait', () => {
  assert.deepEqual(next('Held or Muted?', 1).sort(), ['Email Both Operators', 'P0?']);
});

test('recovered when the next run succeeds and nothing failed after', () => {
  const r = evalRecovery(money(), [run(901, 60)], []);
  assert.equal(r.recovered, true);
  assert.equal(r.reason, 'next_run_succeeded');
});

test('not recovered when no run has succeeded yet', () => {
  const r = evalRecovery(money(), [], []);
  assert.equal(r.recovered, false);
  assert.equal(r.reason, 'no_successful_run_yet');
});

test('not recovered when a later run failed, even if another succeeded', () => {
  const r = evalRecovery(money(), [run(902, 90)], [run(901, 30)]);
  assert.equal(r.recovered, false);
  assert.equal(r.reason, 'later_run_failed');
});

test('runs that started before the failure, or the failed run itself, do not count', () => {
  const r = evalRecovery(money(), [run(899, -120), run(900, 5), { id: '903', startedAt: 'garbage' }], []);
  assert.equal(r.recovered, false);
});

test('only n8n money job failures can auto-resolve', () => {
  for (const ev of [money({ category: 'job_failure' }), money({ source: 'ops_event_webhook' }), money({ workflow_id: 'unknown' }), money({ workflow_id: '' })]) {
    const r = evalRecovery(ev, [run(901, 60)], []);
    assert.equal(r.recovered, false);
    assert.equal(r.reason, 'not_eligible');
  }
});

test('recovery lookups are read-only executions queries scoped to the failed workflow', () => {
  for (const name of ['Find Later Successes', 'Find Later Errors']) {
    const p = node(name).parameters;
    assert.equal(node(name).type, 'n8n-nodes-base.n8n');
    assert.equal(p.operation, 'getAll');
    assert.match(p.filters.workflowId.value, /workflow_id/);
  }
  assert.equal(node('Find Later Successes').parameters.filters.status, 'success');
  assert.equal(node('Find Later Errors').parameters.filters.status, 'error');
});

// Guard: the existing alerting rules are untouched.
function dedupe(ev, rows = []) {
  const out = runCode('Apply Dedupe Window', { 'Normalise and Redact': [ev], 'Find Active Mute': [] }, rows);
  return out[0].json;
}
const base = (o) => ({ source: 'n8n_error_trigger', occurred_ms: T0, summary: 's', text: 't', fingerprint: 'f', ...o });

test('money jobs still alert on the FIRST failure (even a transient gateway error)', () => {
  const r = dedupe(base({ workflow_id: 'wfPayment12345', node_name: 'Run sweeper', error_class: 'HTTP_503', category: 'money_job_failure' }));
  assert.equal(r.hold, false);
  assert.equal(r.is_new, true);
});

test('background ticks still wait for the second transient failure', () => {
  const r = dedupe(base({ workflow_id: 'F25zEWiPoIveARys', node_name: 'Stock sweeper tick', error_class: 'HTTP_502', category: 'job_failure' }));
  assert.equal(r.hold, true);
  const second = dedupe(
    base({ workflow_id: 'F25zEWiPoIveARys', node_name: 'Stock sweeper tick', error_class: 'HTTP_502', category: 'job_failure', occurred_ms: T0 + 60000 }),
    [{ id: 1, fingerprint: 'f', held: 'true', last_seen_ms: T0, incident_id: 'inc-x', occurrences: 1 }],
  );
  assert.equal(second.hold, false);
});

test('escalation email and ack-link flow are still present', () => {
  assert.match(node('Escalate Email to Backup').parameters.jsonBody, /ESCALATED, no ack in 10 min/);
  assert.equal(node('Wait 10 min for Ack').parameters.amount, 10);
});
