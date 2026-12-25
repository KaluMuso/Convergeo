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
const TICKET_ISSUE = 'Dxv8wGBvzkkru5uq';
const SWEEPER = 'F25zEWiPoIveARys';
const MULTI_TRIGGER = 'C1MpTNjrfLACMG3f'; // payment crons: drain 1m + reconcile 30m + sweeper 10m + daily report
const money = (o = {}) => ({
  source: 'n8n_error_trigger', category: 'money_job_failure', severity: 'P0', workflow_id: TICKET_ISSUE, workflow_name: 'Ticket Issue Tick',
  node_name: 'Issue', error_class: 'HTTP_503', execution_id: '900', incident_id: 'inc-test-000001', occurred_ms: T0, ...o,
});
const run = (id, offsetS, status = 'success') => ({ id: String(id), status, startedAt: new Date(T0 + offsetS * 1000).toISOString() });
// n8n public API returns one item shaped { data: [...] }.
const evalRecovery = (ev, runs, extraItems = []) =>
  runCode('Evaluate Recovery', { 'Apply Dedupe Window': [ev], 'Find Later Runs': [{ data: runs }, ...extraItems] })[0].json;
const windowFor = (workflow_id) => runCode('Recovery Window', { 'Apply Dedupe Window': [{ workflow_id }] })[0].json;

test('workflow ships inactive with the pinned shape', () => {
  assert.equal(wf.active, false);
  assert.equal(wf.settings.timezone, 'Africa/Lusaka');
});

test('P0 money failures branch into the recovery check; unrecoverable jobs keep the 10 minute wait', () => {
  assert.deepEqual(next('P0?'), ['Money Job?']);
  assert.deepEqual(next('Money Job?', 0), ['Recovery Window']);
  assert.deepEqual(next('Money Job?', 1), ['Wait 10 min for Ack']);
  assert.deepEqual(next('Recovery Window'), ['Recoverable Job?']);
  assert.deepEqual(next('Recoverable Job?', 0), ['Wait for Recovery']);
  assert.deepEqual(next('Recoverable Job?', 1), ['Wait 10 min for Ack']);
});

test('only allowlisted single-trigger workflows are eligible; multi-trigger workflows never auto-resolve', () => {
  assert.equal(windowFor(TICKET_ISSUE).eligible, true);
  for (const id of [MULTI_TRIGGER, 'zkIe2zW72qp5fcli', '8uzCqny2vSt8U4M4', 'unknown', '']) assert.equal(windowFor(id).eligible, false, id);
  // Evaluate Recovery re-checks the allowlist even if a success run exists
  const r = evalRecovery(money({ workflow_id: MULTI_TRIGGER }), [run(901, 30)]);
  assert.equal(r.recovered, 'false');
  assert.equal(r.reason, 'not_eligible');
});

test('window is one run interval plus 1 minute and total time to escalation stays 10 minutes', () => {
  assert.match(node('Wait for Recovery').parameters.amount, /recovery_wait_min/);
  assert.equal(node('Wait for Recovery').parameters.unit, 'minutes');
  assert.match(node('Wait Remaining Time for Ack').parameters.amount, /10 - /);
  assert.equal(node('Wait 10 min for Ack').parameters.amount, 10);
  for (const [id, mins] of [[TICKET_ISSUE, 2], [SWEEPER, 3], ['vSBWJ110nBIQMasy', 3]]) {
    const w = windowFor(id);
    assert.equal(w.recovery_wait_min, mins, id);
    assert.equal(w.recovery_wait_min + w.ack_wait_min, 10, id);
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
  assert.deepEqual(next('Mark Recovered', 0), ['Email Recovered Note']);
  assert.deepEqual(next('Email Recovered Note'), []);
  const reachable = new Set();
  const walk = (n, out = null) => {
    if (reachable.has(n)) return;
    reachable.add(n);
    (out === null ? Object.values(wf.connections[n]?.main ?? []).flat() : (wf.connections[n]?.main?.[out] ?? [])).forEach((c) => walk(c.node));
  };
  walk('Mark Recovered', 0);
  assert.ok(!reachable.has('Mark Escalated') && !reachable.has('Escalate Email to Backup'));
});

test('failure of the recovery bookkeeping fails toward escalating', () => {
  assert.equal(node('Mark Recovered').onError, 'continueErrorOutput');
  assert.deepEqual(next('Mark Recovered', 1), ['Wait Remaining Time for Ack']);
  assert.equal(node('Find Later Runs').onError, 'continueRegularOutput');
  assert.equal(node('Evaluate Recovery').onError, 'continueRegularOutput');
  assert.match(node('Recovered?').parameters.conditions.conditions[0].leftValue, /String\(/);
});

test('the first failure still emails immediately, before any recovery wait', () => {
  assert.deepEqual(next('Held or Muted?', 1).sort(), ['Email Both Operators', 'P0?']);
});

test('recovered when the next run succeeds and nothing else ran badly', () => {
  const r = evalRecovery(money(), [run(901, 60), run(902, 120)]);
  assert.equal(r.recovered, 'true');
  assert.equal(r.reason, 'next_run_succeeded');
});

test('not recovered when no later run exists', () => {
  assert.equal(evalRecovery(money(), []).reason, 'no_later_run_yet');
  assert.equal(evalRecovery(money(), []).recovered, 'false');
});

test('any later run that is not success blocks recovery: error, crashed, running, waiting, canceled, new', () => {
  for (const status of ['error', 'crashed', 'running', 'waiting', 'canceled', 'new']) {
    const r = evalRecovery(money(), [run(901, 30), run(902, 60, status)]);
    assert.equal(r.recovered, 'false', status);
    assert.equal(r.reason, 'later_run_not_success', status);
  }
});

test('runs that started before the failure, the failed run itself, and bad dates do not count', () => {
  const r = evalRecovery(money(), [run(899, -120), run(900, 5), { id: '903', status: 'success', startedAt: 'garbage' }]);
  assert.equal(r.recovered, 'false');
});

test('a lookup error or malformed result escalates instead of throwing', () => {
  assert.equal(runCode('Evaluate Recovery', { 'Apply Dedupe Window': [money()], 'Find Later Runs': [{ error: 'ECONNREFUSED' }] })[0].json.reason, 'lookup_failed');
  assert.equal(runCode('Evaluate Recovery', { 'Apply Dedupe Window': [money()], 'Find Later Runs': [{ message: 'unauthorized' }] })[0].json.recovered, 'false');
  // lookup node missing entirely: the try/catch still returns recovered false
  const r = runCode('Evaluate Recovery', { 'Apply Dedupe Window': [money()] })[0].json;
  assert.equal(r.recovered, 'false');
});

test('only n8n money job failures can auto-resolve', () => {
  for (const ev of [money({ category: 'job_failure' }), money({ source: 'ops_event_webhook' })]) {
    assert.equal(evalRecovery(ev, [run(901, 60)]).recovered, 'false');
  }
});

test('recovery lookup is a read-only executions query scoped to the failed workflow', () => {
  const n = node('Find Later Runs');
  assert.equal(n.parameters.method, 'GET');
  assert.match(n.parameters.url, /\/api\/v1\/executions/);
  assert.ok(n.parameters.queryParameters.parameters.some((q) => q.name === 'workflowId' && /workflow_id/.test(q.value)));
  assert.ok(!n.parameters.queryParameters.parameters.some((q) => q.name === 'status'), 'must not filter by status');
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

test('a held P0 background tick that fails again 20 minutes later emails at once, not only within 6 minutes', () => {
  const ev = (ms) => base({ workflow_id: TICKET_ISSUE, node_name: 'Issue Paid Ticket Orders', error_class: 'HTTP_502', category: 'money_job_failure', severity: 'P0', occurred_ms: ms });
  const first = dedupe(ev(T0));
  assert.equal(first.hold, true, 'first blip is still held');
  const heldRow = { id: 3, fingerprint: 'f', held: 'true', last_seen_ms: T0, incident_id: 'inc-x', occurrences: 1 };
  for (const gapMin of [1, 7, 20, 29]) {
    const again = dedupe(ev(T0 + gapMin * 60000), [heldRow]);
    assert.equal(again.hold, false, `${gapMin} min`);
    assert.equal(again.is_new, true, `${gapMin} min`);
  }
});

test('a planned-restart mute still holds the repeat failure (no email)', () => {
  const ev = base({ workflow_id: TICKET_ISSUE, node_name: 'Issue Paid Ticket Orders', error_class: 'HTTP_502', category: 'money_job_failure', severity: 'P0', occurred_ms: T0 + 20 * 60000 });
  const mute = { id: 1, until_ms: T0 + 25 * 60000 };
  const out = runCode('Apply Dedupe Window', { 'Normalise and Redact': [ev], 'Find Active Mute': [mute] },
    [{ id: 3, fingerprint: 'f', held: 'true', last_seen_ms: T0, incident_id: 'inc-x', occurrences: 1 }]);
  assert.equal(out[0].json.hold, true);
});

test('escalation email and ack-link flow are still present', () => {
  assert.match(node('Escalate Email to Backup').parameters.jsonBody, /ESCALATED, no ack in 10 min/);
  assert.equal(node('Wait 10 min for Ack').parameters.amount, 10);
});

test('fail, recover, fail again within 30 minutes alerts again (recovered row is ignored by dedupe)', () => {
  const ev = base({ workflow_id: TICKET_ISSUE, node_name: 'Issue', error_class: 'HTTP_500', category: 'money_job_failure', fingerprint: 'fp1', occurred_ms: T0 + 5 * 60000 });
  const recoveredRow = { id: 7, fingerprint: 'fp1', held: 'false', recovered: 'true', last_seen_ms: 0, incident_id: 'inc-old', occurrences: 1 };
  const again = dedupe(ev, [recoveredRow]);
  assert.equal(again.is_new, true);
  assert.equal(again.hold, false);
  // control: the same row without the recovered flag is a duplicate and would be suppressed
  const dup = dedupe(ev, [{ ...recoveredRow, recovered: undefined, last_seen_ms: T0 }]);
  assert.equal(dup.is_new, false);
  // and the recovery step zeroes last_seen_ms
  assert.equal(node('Mark Recovered').parameters.columns.value.last_seen_ms, 0);
  assert.equal(node('Mark Recovered').parameters.columns.value.recovered, true);
});

test('nodes after the recovery path never use paired-item .item (items no longer pair there)', () => {
  const names = ['Recoverable Job?', 'Wait for Recovery', 'Find Later Runs', 'Evaluate Recovery', 'Recovered?', 'Mark Recovered', 'Email Recovered Note',
    'Wait Remaining Time for Ack', 'Read Ack State', 'Still Unacknowledged?', 'Mark Escalated', 'Escalate Email to Backup'];
  for (const n of names) assert.doesNotMatch(JSON.stringify(node(n).parameters), /\)\.item\b|\$item\b/, n);
  assert.match(JSON.stringify(node('Escalate Email to Backup').parameters), /Apply Dedupe Window'\)\.first\(\)/);
});
