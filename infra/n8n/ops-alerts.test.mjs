// node --test infra/n8n/ops-alerts.test.mjs
// Dry runs of the Code nodes in the ops alert workflows (uptime, metrics, money, P2 digest, Lighthouse).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

const load = (f) => JSON.parse(readFileSync(new URL(`./${f}`, import.meta.url), 'utf8'));
const FILES = ['ops-uptime-checks.json', 'ops-metrics-ingest.json', 'ops-money-checks.json', 'ops-p2-digest.json', 'ops-lighthouse-weekly.json'];

// Run a Code node. byNode: node name -> json (for $('name').first()); input: $input.first().json; sd: static data object.
function run(file, nodeName, { byNode = {}, input = {}, sd = {}, env = {}, now = Date.parse('2026-12-11T10:00:00Z') } = {}) {
  const node = load(file).nodes.find((n) => n.name === nodeName);
  assert.ok(node, nodeName);
  const RealDate = Date;
  class FakeDate extends RealDate { constructor(...a) { super(...(a.length ? a : [now])); } static now() { return now; } }
  const ctx = {
    $: (n) => ({ first: () => ({ json: byNode[n] ?? {} }) }),
    $input: { first: () => ({ json: input }), all: () => [{ json: input }] },
    $getWorkflowStaticData: () => sd, $env: env, Date: FakeDate, Math, Number, String, Object, JSON, Array, isNaN, isFinite, RegExp,
  };
  const out = new vm.Script(`(function(){${node.parameters.jsCode}})()`).runInContext(vm.createContext(ctx));
  return JSON.parse(JSON.stringify(out.map((i) => i.json)));
}

test('every ops workflow ships inactive, Lusaka time, with no inline secrets', () => {
  for (const f of FILES) {
    const w = load(f);
    assert.equal(w.active, false, f);
    assert.equal(w.settings.timezone, 'Africa/Lusaka', f);
    const raw = JSON.stringify(w);
    assert.ok(!/Bearer\s+[A-Za-z0-9]{20,}|re_[A-Za-z0-9]{20,}|sb_secret_/.test(raw), `${f} has a secret`);
    assert.ok(w.nodes.every((n) => !n.credentials || Object.values(n.credentials).every((c) => c.id === 'REPLACE_WITH_CREDENTIAL_ID')), f);
  }
});

test('operator addresses come from env, not the file; brand is Convergeo', () => {
  for (const f of FILES) {
    const raw = JSON.stringify(load(f));
    assert.ok(!/@gmail\.com/.test(raw), `${f} hardcodes an address`);
    assert.ok(!/Vergeo5 Alert/.test(raw), `${f} uses the old brand in the alert`);
  }
  const email = load('ops-uptime-checks.json').nodes.find((n) => n.name === 'Email Both Operators');
  assert.match(email.parameters.jsonBody, /OPS_ALERT_EMAIL_TO/);
  assert.match(email.parameters.jsonBody, /Convergeo Alert/);
});

test('SMS nodes ship disabled while no SMS provider is live', () => {
  for (const f of ['ops-uptime-checks.json', 'ops-money-checks.json']) {
    const sms = load(f).nodes.filter((n) => /^SMS/.test(n.name));
    assert.equal(sms.length, 1, f);
    assert.equal(sms[0].disabled, true, f);
  }
});

// ---- uptime ----
const ACCESS = { statusCode: 302, headers: { location: 'https://vergeo.cloudflareaccess.com/cdn-cgi/access/login/admin.vergeo5.com' }, body: '' };
const up = (shop = 200, api = 200, ready = 200) => ({
  'Check Shop': { statusCode: shop, body: 'ok' }, 'Check Vendor': { statusCode: 200, body: '{"status":"ok"}' }, 'Check Admin': ACCESS,
  'Check API health': { statusCode: api, body: 'ok' },
  'Check API ready': { statusCode: ready, body: '{"status":"ok","search_rpc":"ok"}' },
});
const UT = 'ops-uptime-checks.json';
test('uptime: two failures do not alert, the third pages P0 once, no reminders, one recovery email', () => {
  const sd = {}; const t = (m, b) => run(UT, 'Evaluate', { byNode: b, sd, now: Date.parse('2026-12-11T10:00:00Z') + m * 60000 });
  assert.deepEqual(t(0, up(503)), []);
  assert.deepEqual(t(1, up(503)), []);
  const a = t(2, up(503));
  assert.equal(a.length, 1); assert.equal(a[0].severity, 'P0'); assert.equal(a[0].kind, 'open'); assert.equal(a[0].key, 'shop');
  assert.deepEqual(t(3, up(503)), []);
  assert.deepEqual(t(200, up(503)), []); // once per outage, even hours later
  const r = t(201, up());
  assert.equal(r.length, 1); assert.equal(r[0].kind, 'recover');
  assert.deepEqual(t(202, up()), []);
});
test('uptime: a transient blip between good checks never alerts; network error counts as a failure', () => {
  const sd = {}; const t = (b) => run(UT, 'Evaluate', { byNode: b, sd });
  t(up(500)); t(up(500)); t(up()); t(up(500)); assert.deepEqual(t(up(500)), []);
  const err = { ...up(), 'Check API ready': { error: { code: 'ECONNREFUSED' } } };
  t(err); t(err); const a = t(err);
  assert.equal(a.length, 1); assert.equal(a[0].key, 'api_ready');
});
test('uptime: readyz must say status ok, a 200 with degraded body is down', () => {
  const sd = {}; const b = { ...up(), 'Check API ready': { statusCode: 200, body: '{"status":"degraded"}' } };
  run(UT, 'Evaluate', { byNode: b, sd }); run(UT, 'Evaluate', { byNode: b, sd });
  assert.equal(run(UT, 'Evaluate', { byNode: b, sd })[0].key, 'api_ready');
});
test('uptime: admin 302 to Cloudflare sign-in is up; a 5xx, timeout or redirect elsewhere is down', () => {
  const down = (admin) => { const sd = {}; const b = { ...up(), 'Check Admin': admin }; run(UT, 'Evaluate', { byNode: b, sd }); run(UT, 'Evaluate', { byNode: b, sd }); return run(UT, 'Evaluate', { byNode: b, sd }); };
  assert.deepEqual(down(ACCESS), []);
  assert.equal(down({ statusCode: 502, body: 'bad gateway' })[0].key, 'admin');
  assert.equal(down({ statusCode: 302, headers: { location: 'https://evil.example/login' }, body: '' })[0].key, 'admin');
  assert.equal(down({ error: { code: 'ETIMEDOUT' } })[0].key, 'admin');
});
test('uptime: vendor Vercel browser check counts as up, a plain 403/5xx or missing deployment is down', () => {
  const down = (vendor) => { const sd = {}; const b = { ...up(), 'Check Vendor': vendor }; run(UT, 'Evaluate', { byNode: b, sd }); run(UT, 'Evaluate', { byNode: b, sd }); return run(UT, 'Evaluate', { byNode: b, sd }); };
  assert.deepEqual(down({ statusCode: 429, headers: { 'x-vercel-mitigated': 'challenge' }, body: '' }), []);
  assert.deepEqual(down({ statusCode: 403, headers: {}, body: '<title>Vercel Security Checkpoint</title>' }), []);
  assert.equal(down({ statusCode: 403, headers: {}, body: 'forbidden' })[0].key, 'vendor');
  assert.equal(down({ statusCode: 404, headers: { 'x-vercel-error': 'DEPLOYMENT_NOT_FOUND' }, body: 'x' })[0].key, 'vendor');
  assert.equal(down({ statusCode: 500, body: 'x' })[0].key, 'vendor');
});
test('uptime: admin check does not follow redirects; every check has a short timeout', () => {
  const w = load(UT); const n = (x) => w.nodes.find((k) => k.name === x);
  assert.equal(n('Check Admin').parameters.options.redirect.redirect.followRedirects, false);
  for (const k of ['Check Shop', 'Check Vendor', 'Check Admin', 'Check API health', 'Check API ready']) assert.ok(n(k).parameters.options.timeout <= 10000, k);
  assert.equal(w.active, false);
});

// ---- metrics ----
const push = (o = {}) => ({ body: { api: { requests: 100, err5xx: 0, p95_ms: 300 }, host: { cpu_pct: 20, mem_pct: 40, disk_pct: 50 }, supabase: { cpu_pct: 10, conn_pct: 20 }, ...o } });
test('metrics: p95 over 1.5s needs two consecutive windows (10 min)', () => {
  const sd = {}; const t = (o) => run('ops-metrics-ingest.json', 'Evaluate', { input: push(o), sd });
  const slow = { api: { requests: 100, err5xx: 0, p95_ms: 2000 } };
  assert.deepEqual(t(slow), []);
  const a = t(slow); assert.equal(a.length, 1); assert.equal(a[0].severity, 'P1'); assert.equal(a[0].key, 'api_p95');
  assert.equal(t({}).filter((x) => x.kind === 'recover').length, 1);
});
test('metrics: 5xx over 2% alerts at once, but only with enough traffic', () => {
  const t = (api) => run('ops-metrics-ingest.json', 'Evaluate', { input: push({ api }), sd: {} });
  assert.equal(t({ requests: 100, err5xx: 3, p95_ms: 100 })[0].key, 'api_5xx');
  assert.deepEqual(t({ requests: 5, err5xx: 5, p95_ms: 100 }), []); // too little traffic to judge
  assert.deepEqual(t({ requests: 100, err5xx: 2, p95_ms: 100 }), []); // exactly 2% is not over
});
test('metrics: disk alerts at once; cpu, memory, supabase need 15 minutes; null readings never alert', () => {
  assert.equal(run('ops-metrics-ingest.json', 'Evaluate', { input: push({ host: { cpu_pct: 20, mem_pct: 40, disk_pct: 81 } }), sd: {} })[0].key, 'host_disk');
  const sd = {}; const t = (o) => run('ops-metrics-ingest.json', 'Evaluate', { input: push(o), sd });
  const hot = { host: { cpu_pct: 95, mem_pct: 40, disk_pct: 50 }, supabase: { cpu_pct: 71, conn_pct: 81 } };
  assert.deepEqual(t(hot), []); assert.deepEqual(t(hot), []);
  assert.deepEqual(t(hot).map((x) => x.key).sort(), ['host_cpu', 'supabase_conn', 'supabase_cpu']);
  assert.deepEqual(run('ops-metrics-ingest.json', 'Evaluate', { input: push({ supabase: { cpu_pct: null, conn_pct: null } }), sd: {} }), []);
});
test('metrics heartbeat: silent before the first push, P1 when pushes stop, once per 6h', () => {
  const sd = {}; const T = Date.parse('2026-12-11T10:00:00Z');
  assert.deepEqual(run('ops-metrics-ingest.json', 'Evaluate heartbeat', { sd, now: T }), []);
  run('ops-metrics-ingest.json', 'Evaluate', { input: push(), sd, now: T });
  assert.deepEqual(run('ops-metrics-ingest.json', 'Evaluate heartbeat', { sd, now: T + 10 * 60000 }), []);
  const a = run('ops-metrics-ingest.json', 'Evaluate heartbeat', { sd, now: T + 25 * 60000 });
  assert.equal(a.length, 1); assert.equal(a[0].category, 'metrics_push_missing');
  assert.deepEqual(run('ops-metrics-ingest.json', 'Evaluate heartbeat', { sd, now: T + 35 * 60000 }), []);
});

// ---- money ----
const money = (o = {}) => ({ lenco_webhook_bad_signature_15m: 0, lenco_webhook_unprocessed_10m: 0, payments_stuck_30m: 0, lenco_available_balance_ngwee: 500000, payouts_due_ngwee: 100000, in_stock_listings: 60, ...o });
test('money: stuck payment and unprocessed webhook are P0 on the first look', () => {
  const t = (o) => run('ops-money-checks.json', 'Evaluate', { input: money(o), sd: {} });
  assert.deepEqual(t({}), []);
  assert.deepEqual([t({ payments_stuck_30m: 1 })[0].severity, t({ payments_stuck_30m: 1 })[0].category], ['P0', 'payment_stuck']);
  assert.equal(t({ lenco_webhook_unprocessed_10m: 1 })[0].category, 'lenco_webhook_failures');
  assert.deepEqual(t({ lenco_webhook_bad_signature_15m: 2 }), []); // below 3 is probe noise
  assert.equal(t({ lenco_webhook_bad_signature_15m: 3 })[0].severity, 'P0');
});
test('money: balance below payouts due needs 2 checks; equal is fine; money text uses ngwee correctly', () => {
  const sd = {}; const t = (o) => run('ops-money-checks.json', 'Evaluate', { input: money(o), sd });
  const low = { lenco_available_balance_ngwee: 950, payouts_due_ngwee: 1726 };
  assert.deepEqual(t(low), []);
  const a = t(low); assert.equal(a[0].category, 'lenco_balance_low'); assert.match(a[0].summary, /K9\.50/); assert.match(a[0].summary, /K17\.26/);
  assert.equal(t({}).filter((x) => x.kind === 'recover').length, 1);
  assert.deepEqual(run('ops-money-checks.json', 'Evaluate', { input: money({ lenco_available_balance_ngwee: 1726 }), sd: {} }), []);
});
test('money: API errors or a changed body never create money alerts; unreadable balance is only P1 after 30 min', () => {
  assert.deepEqual(run('ops-money-checks.json', 'Evaluate', { input: { error: { message: 'x' } }, sd: {} }), []);
  assert.deepEqual(run('ops-money-checks.json', 'Evaluate', { input: { detail: 'Not Found' }, sd: {} }), []);
  const sd = {}; let out = [];
  for (let i = 0; i < 6; i++) out = run('ops-money-checks.json', 'Evaluate', { input: money({ lenco_available_balance_ngwee: null }), sd });
  assert.equal(out[0].severity, 'P1'); assert.equal(out[0].category, 'lenco_balance_unreadable');
});

// ---- digest + lighthouse ----
const env = { OPS_SUPABASE_DB_LIMIT_BYTES: '1000', OPS_SUPABASE_STORAGE_LIMIT_BYTES: '1000', OPS_FIXED_MONTHLY_USD: '30' };
const dig = (o = {}) => ({ 'Fetch Ops Money': { in_stock_listings: 60 }, 'Cloudinary Usage': { credits: { used_percent: 10 } },
  'Supabase Usage': [{ db_bytes: 100, storage_bytes: 100 }], 'OpenRouter Usage': { data: { usage_monthly: 5 } }, ...o });
test('digest: silent when all is well; flags each threshold', () => {
  assert.deepEqual(run('ops-p2-digest.json', 'Evaluate', { byNode: dig(), env, sd: {} }), []);
  const o = run('ops-p2-digest.json', 'Evaluate', { env, sd: {}, byNode: dig({ 'Cloudinary Usage': { credits: { used_percent: 71 } }, 'Supabase Usage': [{ db_bytes: 850, storage_bytes: 100 }], 'OpenRouter Usage': { data: { usage_monthly: 25 } } }) });
  assert.equal(o[0].severity, 'P2');
  for (const re of [/Cloudinary is at 71%/, /database is at 85%/, /\$55\.00/]) assert.match(o[0].summary, re);
});
test('digest: listings drop of 10% or more day over day is flagged; 9% is not', () => {
  const sd = {}; const T = Date.parse('2026-12-11T05:00:00Z');
  run('ops-p2-digest.json', 'Evaluate', { byNode: dig(), env, sd, now: T });
  assert.deepEqual(run('ops-p2-digest.json', 'Evaluate', { byNode: dig({ 'Fetch Ops Money': { in_stock_listings: 55 } }), env, sd, now: T + 86400000 }), []);
  const o = run('ops-p2-digest.json', 'Evaluate', { byNode: dig({ 'Fetch Ops Money': { in_stock_listings: 49 } }), env, sd, now: T + 2 * 86400000 });
  assert.match(o[0].summary, /fell from 55 to 49/);
});
test('digest: a source that cannot be read is reported, never silently treated as fine', () => {
  const o = run('ops-p2-digest.json', 'Evaluate', { byNode: dig({ 'Cloudinary Usage': { error: { message: '401' } }, 'OpenRouter Usage': {} }), env, sd: {} });
  assert.match(o[0].summary, /Could not read: Cloudinary usage, OpenRouter spend/);
});
test('lighthouse: only scores under 90 or unmeasurable pages produce a P2', () => {
  const ok = (s) => ({ lighthouseResult: { categories: { performance: { score: s } } } });
  const good = { 'Lighthouse Home': ok(0.95), 'Lighthouse Categories': ok(0.9), 'Lighthouse Search': ok(0.92) };
  assert.deepEqual(run('ops-lighthouse-weekly.json', 'Evaluate', { byNode: good }), []);
  const o = run('ops-lighthouse-weekly.json', 'Evaluate', { byNode: { ...good, 'Lighthouse Home': ok(0.89), 'Lighthouse Search': { error: {} } } });
  assert.match(o[0].summary, /\/en scored 89/); assert.match(o[0].summary, /Could not measure/);
});
