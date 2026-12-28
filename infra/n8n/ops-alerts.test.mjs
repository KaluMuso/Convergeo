// node --test infra/n8n/ops-alerts.test.mjs
// Dry runs of the Code nodes in the ops alert workflows (uptime, metrics, money, P2 digest, Lighthouse).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import vm from 'node:vm';

const load = (f) => JSON.parse(readFileSync(new URL(`./${f}`, import.meta.url), 'utf8'));
const FILES = ['ops-uptime-checks.json', 'ops-metrics-ingest.json', 'ops-money-checks.json', 'ops-p2-digest.json', 'ops-lighthouse-weekly.json', 'ops-failure-alert.json'];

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
  assert.match(email.parameters.jsonBody, /Settings \(alert address\)/);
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
  // n8n puts the text body in `data` (fullResponse + text format), not `body`.
  'Check Shop': { statusCode: shop, data: '{"status":"ok","app":"customer"}' }, 'Check Vendor': { statusCode: 200, data: '{"status":"ok"}' }, 'Check Admin': ACCESS,
  'Check API health': { statusCode: api, data: '{"status":"ok"}' },
  'Check API ready': { statusCode: ready, data: '{"status":"ok","search_rpc":"ok"}' },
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
  const sd = {}; const b = { ...up(), 'Check API ready': { statusCode: 200, data: '{"status":"degraded"}' } };
  run(UT, 'Evaluate', { byNode: b, sd }); run(UT, 'Evaluate', { byNode: b, sd });
  assert.equal(run(UT, 'Evaluate', { byNode: b, sd })[0].key, 'api_ready');
});
test('uptime: admin 302 to Cloudflare sign-in is up; a 5xx, timeout or redirect elsewhere is down', () => {
  const down = (admin) => { const sd = {}; const b = { ...up(), 'Check Admin': admin }; run(UT, 'Evaluate', { byNode: b, sd }); run(UT, 'Evaluate', { byNode: b, sd }); return run(UT, 'Evaluate', { byNode: b, sd }); };
  assert.deepEqual(down(ACCESS), []);
  assert.equal(down({ statusCode: 502, data: 'bad gateway' })[0].key, 'admin');
  assert.equal(down({ statusCode: 302, headers: { location: 'https://evil.example/login' }, body: '' })[0].key, 'admin');
  assert.equal(down({ error: { code: 'ETIMEDOUT' } })[0].key, 'admin');
});
test('uptime: vendor Vercel browser check counts as up, a plain 403/5xx or missing deployment is down', () => {
  const down = (vendor) => { const sd = {}; const b = { ...up(), 'Check Vendor': vendor }; run(UT, 'Evaluate', { byNode: b, sd }); run(UT, 'Evaluate', { byNode: b, sd }); return run(UT, 'Evaluate', { byNode: b, sd }); };
  assert.deepEqual(down({ statusCode: 429, headers: { 'x-vercel-mitigated': 'challenge' }, body: '' }), []);
  assert.deepEqual(down({ statusCode: 403, headers: {}, data: '<title>Vercel Security Checkpoint</title>' }), []);
  assert.equal(down({ statusCode: 403, headers: {}, data: 'forbidden' })[0].key, 'vendor');
  assert.equal(down({ statusCode: 404, headers: { 'x-vercel-error': 'DEPLOYMENT_NOT_FOUND' }, data: 'x' })[0].key, 'vendor');
  assert.equal(down({ statusCode: 500, data: 'x' })[0].key, 'vendor');
});
test('uptime: lookalike Access redirects, a 200 page and a challenge header on a 503 do not count as up', () => {
  const down = (k, r) => { const sd = {}; const b = { ...up(), [k]: r }; run(UT, 'Evaluate', { byNode: b, sd }); run(UT, 'Evaluate', { byNode: b, sd }); return run(UT, 'Evaluate', { byNode: b, sd }); };
  for (const loc of ['https://evil.example/?u=cloudflareaccess.com', 'https://cloudflareaccess.com.evil.io/', 'https://evil.example/cdn-cgi/access/x']) {
    assert.equal(down('Check Admin', { statusCode: 302, headers: { location: loc }, data: '' })[0].key, 'admin', loc);
  }
  assert.equal(down('Check Admin', { statusCode: 200, data: 'see cloudflareaccess.com' })[0].key, 'admin');
  assert.equal(down('Check Vendor', { statusCode: 503, headers: { 'x-vercel-mitigated': 'challenge' }, data: '' })[0].key, 'vendor');
  assert.equal(down('Check Shop', { statusCode: 200, data: '<html>broken lookup</html>' })[0].key, 'shop');
});
test('uptime: a failed alert email is retried next check, and a failed recovery email is retried too', () => {
  const sd = {}; const ev = (b) => run(UT, 'Evaluate', { byNode: b, sd });
  const confirm = (sent, out) => { const node = load(UT).nodes.find((n) => n.name === 'Confirm email sent'); const ctx = { $: () => ({ all: () => sent.map((json) => ({ json })) }), $input: { all: () => out.map((json) => ({ json })) }, $getWorkflowStaticData: () => sd };
    return JSON.parse(JSON.stringify(new vm.Script(`(function(){${node.parameters.jsCode}})()`).runInContext(vm.createContext(ctx)))); };
  const bad = up(503); ev(bad); ev(bad);
  const a1 = ev(bad); assert.equal(a1.length, 1);
  assert.equal(confirm(a1, [{ error: { message: 'x' } }]).length, 1); // Resend refused
  const a2 = ev(bad); assert.equal(a2.length, 1); // tries again
  assert.deepEqual(confirm(a2, [{ id: 're_1' }]), []);
  assert.deepEqual(ev(bad), []); // once sent, once per outage
  const r1 = ev(up()); assert.equal(r1[0].kind, 'recover');
  confirm(r1, [{ error: {} }]);
  assert.equal(ev(up())[0].kind, 'recover');
});
test('uptime: email node does not retry; confirm node is wired and handles two alerts in one run', () => {
  const w = load(UT); const e = w.nodes.find((n) => n.name === 'Email Both Operators');
  assert.equal(e.retryOnFail, undefined);
  const chain = ['Every minute', 'Settings (alert address)', 'Check Shop', 'Check Vendor', 'Check Admin', 'Check API health', 'Check API ready', 'Evaluate'];
  for (let i = 0; i < chain.length - 1; i++) assert.ok(w.connections[chain[i]].main[0].some((c) => c.node === chain[i + 1]), chain[i]);
  assert.ok(w.connections.Evaluate.main[0].some((c) => c.node === 'Email Both Operators'));
  assert.ok(w.connections['Email Both Operators'].main[0].some((c) => c.node === 'Confirm email sent'));
  const sd = {}; const ev = (b) => run(UT, 'Evaluate', { byNode: b, sd });
  const bad = { ...up(503), 'Check Vendor': { statusCode: 500, data: 'x' } }; ev(bad); ev(bad);
  const sent = ev(bad); assert.equal(sent.length, 2);
  const node = w.nodes.find((n) => n.name === 'Confirm email sent');
  const ctx = { $: () => ({ all: () => sent.map((json) => ({ json })) }), $input: { all: () => [{ json: { error: {} } }, { json: { id: 're_2' } }] }, $getWorkflowStaticData: () => sd };
  const failed = JSON.parse(JSON.stringify(new vm.Script(`(function(){${node.parameters.jsCode}})()`).runInContext(vm.createContext(ctx))));
  assert.deepEqual(failed.map((f) => f.json.key), [sent[0].key]);
  assert.deepEqual(ev(bad).map((a) => a.key), [sent[0].key]);
});
test('uptime: Access regex needs https, a cloudflareaccess.com host and a slash', () => {
  const sd = {}; const b = { ...up(), 'Check Admin': { statusCode: 302, headers: { location: 'http://x.cloudflareaccess.com/a' }, data: '' } };
  run(UT, 'Evaluate', { byNode: b, sd }); run(UT, 'Evaluate', { byNode: b, sd });
  assert.equal(run(UT, 'Evaluate', { byNode: b, sd })[0].key, 'admin');
  const sd2 = {}; const c = { ...up(), 'Check Admin': { statusCode: 302, headers: { location: 'https://x.cloudflareaccess.com.evil.io/' }, data: '' } };
  run(UT, 'Evaluate', { byNode: c, sd: sd2 }); run(UT, 'Evaluate', { byNode: c, sd: sd2 });
  assert.equal(run(UT, 'Evaluate', { byNode: c, sd: sd2 })[0].key, 'admin');
});
test('uptime: no $env use; the alert address is a placeholder that fails loudly until King sets it', () => {
  const w = load(UT); const raw = JSON.stringify(w.nodes.filter((n) => !/^SMS/.test(n.name) || !n.disabled)); // the disabled SMS node is the only one allowed
  assert.ok(!/\$env/.test(raw), 'uptime workflow must not read $env outside the disabled SMS node');
  const node = w.nodes.find((n) => n.name === 'Settings (alert address)');
  assert.match(node.parameters.jsCode, /REPLACE_WITH_ALERT_EMAIL/);
  const runIt = (code) => new vm.Script(`(function(){${code}})()`).runInContext(vm.createContext({ Error }));
  assert.throws(() => runIt(node.parameters.jsCode), /Settings \(alert address\)/);
  const ok = runIt(node.parameters.jsCode.replace('REPLACE_WITH_ALERT_EMAIL', 'ops@example.com, b@example.com'));
  assert.deepEqual(JSON.parse(JSON.stringify(ok[0].json.alert_to)), ['ops@example.com', 'b@example.com']);
  assert.throws(() => runIt(node.parameters.jsCode.replace('REPLACE_WITH_ALERT_EMAIL', 'not-an-address')));
  assert.ok(w.connections['Every minute'].main[0].some((c) => c.node === 'Settings (alert address)'));
  assert.ok(w.connections['Settings (alert address)'].main[0].some((c) => c.node === 'Check Shop'));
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
test('money: a clip stuck in screening is P1 once, reminds daily, and clears', () => {
  const sd = {}; const T = Date.parse('2026-12-27T10:00:00Z');
  const t = (n, hours) => run('ops-money-checks.json', 'Evaluate', { input: money({ clips_stuck_screening_30m: n }), sd, now: T + hours * 3600000 });
  assert.deepEqual(t(0, 0), []);
  const a = t(2, 1); assert.equal(a.length, 1);
  assert.deepEqual([a[0].severity, a[0].category, a[0].kind], ['P1', 'clips_stuck', 'open']); assert.match(a[0].summary, /^2 video clip/);
  assert.deepEqual(t(2, 2.1), []); // money alerts repeat hourly, this one does not
  assert.deepEqual(t(2, 24.9), []);
  assert.match(t(2, 25)[0].summary, /Still open/);
  assert.match(t(3, 25.1)[0].summary, /^3 video clip/); // more stuck clips are told at once
  assert.deepEqual(t(3, 25.2), []);
  assert.deepEqual(t(2, 25.3), []); // fewer is not news
  assert.match(t(3, 25.4)[0].summary, /^3 video clip/); // one handled, a new one stuck: told at once
  assert.equal(t(0, 26)[0].kind, 'recover');
});
test('money: an unreadable or missing clip count neither opens nor clears the clip alert, and money alerts still work', () => {
  const sd = {}; const t = (o) => run('ops-money-checks.json', 'Evaluate', { input: money(o), sd });
  assert.deepEqual(t({}), []); // older API without the field
  assert.equal(t({ clips_stuck_screening_30m: 1 }).length, 1);
  assert.deepEqual(t({ clips_stuck_screening_30m: null }), []);
  assert.deepEqual(t({ clips_stuck_screening_30m: null, payments_stuck_30m: 1 }).map((x) => x.category), ['payment_stuck']);
  assert.deepEqual(t({ clips_stuck_screening_30m: 0, payments_stuck_30m: 1 }).map((x) => [x.category, x.kind]), [['clips_stuck', 'recover']]);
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

// ---- alert router: no personal addresses in the repo, recipients come from one settings node ----
test('no workflow file in infra/n8n carries a personal address or phone number', () => {
  const dir = new URL('./', import.meta.url);
  const files = readdirSync(dir).filter((f) => f.endsWith('.json'));
  assert.ok(files.length > 5);
  for (const f of files) {
    const raw = readFileSync(new URL(f, dir), 'utf8');
    const addrs = raw.match(/[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/g) || [];
    for (const a of addrs) assert.ok(/@(mail\.)?vergeo5\.com$/.test(a), `${f} has a personal address`);
    assert.ok(!/\+?260\d{9}/.test(raw), `${f} has a phone number`);
  }
});

test('alert router: recipients come from the Settings node, which fails loudly on the placeholder', () => {
  const w = load('ops-alert-router.json');
  assert.equal(w.active, false);
  const S = 'Settings (alert addresses)';
  for (const t of ['On Workflow Error', 'API Health Event Webhook']) {
    assert.ok(w.connections[t].main[0].some((c) => c.node === S), t);
    assert.ok(!w.connections[t].main[0].some((c) => c.node === 'Normalise and Redact'), t);
  }
  assert.ok(w.connections[S].main[0].some((c) => c.node === 'Normalise and Redact'));
  for (const n of ['Email Both Operators', 'Escalate Email to Backup', 'Email Recovered Note']) {
    const body = w.nodes.find((x) => x.name === n).parameters.jsonBody;
    assert.ok(body.includes(`$('${S}').first().json.alert_to`), n);
  }
  assert.throws(() => run('ops-alert-router.json', S, { input: { x: 1 } }), /Settings \(alert addresses\)/);
  // With a real address filled in, the trigger payload passes through with alert_to added.
  const node = w.nodes.find((x) => x.name === S);
  const code = node.parameters.jsCode.replace('REPLACE_WITH_ALERT_EMAIL', 'ops@vergeo5.com, two@vergeo5.com');
  const ctx = { $input: { all: () => [{ json: { execution: { id: '1' } } }] }, Object, Error };
  const out = new vm.Script(`(function(){${code}})()`).runInContext(vm.createContext(ctx));
  const j = JSON.parse(JSON.stringify(out.map((i) => i.json)));
  assert.deepEqual(j[0].alert_to, ['ops@vergeo5.com', 'two@vergeo5.com']);
  assert.equal(j[0].execution.id, '1');
});

// ---- failure alert (error workflow) ----
const FA = 'ops-failure-alert.json';
const errIn = (name = 'Ops alert router (production)', node = 'Send Email', status = 'error') => ({ workflow: { name }, execution: { lastNodeExecuted: node, status, error: { message: 'secret token abc', stack: 'x' }, id: '1' } });
test('failure alert: one email per 30 minutes per workflow and node, metadata only', () => {
  const sd = {}; const t = (m, i) => run(FA, 'Evaluate', { input: i, sd, now: Date.parse('2026-12-24T10:00:00Z') + m * 60000 });
  const a = t(0, errIn()); assert.equal(a.length, 1); assert.equal(a[0].workflow, 'Ops alert router (production)');
  assert.ok(!JSON.stringify(a).includes('secret'));
  assert.deepEqual(t(5, errIn()), []);
  assert.equal(t(5, errIn('Ops alert router (production)', 'Other node')).length, 1);
  assert.equal(t(31, errIn()).length, 1);
});
test('failure alert: odd characters are stripped and a refused email is retried on the next failure', () => {
  const sd = {}; const a = run(FA, 'Evaluate', { input: errIn('Router <script>\nSecret=abc123'), sd });
  assert.ok(!/[<>\n=]/.test(a[0].workflow));
  const node = load(FA).nodes.find((n) => n.name === 'Confirm email sent');
  const ctx = { $: () => ({ all: () => a.map((json) => ({ json })) }), $input: { all: () => [{ json: { error: {} } }] }, $getWorkflowStaticData: () => sd };
  new vm.Script(`(function(){${node.parameters.jsCode}})()`).runInContext(vm.createContext(ctx));
  assert.equal(run(FA, 'Evaluate', { input: errIn('Router <script>\nSecret=abc123'), sd }).length, 1);
});
test('failure alert: reads no $env, settings node holds a placeholder that fails loudly, wired first', () => {
  const w = load(FA); assert.ok(!/\$env/.test(JSON.stringify(w)));
  const node = w.nodes.find((n) => n.name === 'Settings (alert address)');
  assert.equal(node.onError, undefined);
  const runIt = (code) => new vm.Script(`(function(){${code}})()`).runInContext(vm.createContext({ Error, Object, $input: { first: () => ({ json: errIn() }) } }));
  assert.throws(() => runIt(node.parameters.jsCode), /Settings \(alert address\)/);
  assert.throws(() => runIt(node.parameters.jsCode.replace('REPLACE_WITH_ALERT_EMAIL', 'nope')));
  const ok = JSON.parse(JSON.stringify(runIt(node.parameters.jsCode.replace('REPLACE_WITH_ALERT_EMAIL', 'a@example.com'))));
  assert.deepEqual(ok[0].json.alert_to, ['a@example.com']); assert.equal(ok[0].json.workflow.name, 'Ops alert router (production)');
  assert.deepEqual(w.connections['Workflow Error Trigger'].main[0].map((c) => c.node), ['Settings (alert address)']);
  assert.deepEqual(w.connections['Settings (alert address)'].main[0].map((c) => c.node), ['Evaluate']);
  const email = w.nodes.find((n) => n.name === 'Email Both Operators');
  assert.match(email.parameters.jsonBody, /to: \$json\.alert_to/); assert.equal(email.retryOnFail, undefined);
});
test('failure alert: an accepted email keeps the dedupe key; wiring and recipient survive', () => {
  const w = load(FA); const sd = {};
  const a = run(FA, 'Evaluate', { input: { ...errIn(), alert_to: ['a@example.com'], env_label: 'production' }, sd });
  assert.deepEqual(a[0].alert_to, ['a@example.com']);
  const node = w.nodes.find((n) => n.name === 'Confirm email sent');
  const ctx = { $: () => ({ all: () => a.map((json) => ({ json })) }), $input: { all: () => [{ json: { id: 're_1' } }] }, $getWorkflowStaticData: () => sd };
  assert.deepEqual(JSON.parse(JSON.stringify(new vm.Script(`(function(){${node.parameters.jsCode}})()`).runInContext(vm.createContext(ctx)))), []);
  assert.deepEqual(run(FA, 'Evaluate', { input: errIn(), sd }), []);
  assert.deepEqual(w.connections.Evaluate.main[0].map((c) => c.node), ['Email Both Operators']);
  assert.deepEqual(w.connections['Email Both Operators'].main[0].map((c) => c.node), ['Confirm email sent']);
  const email = w.nodes.find((n) => n.name === 'Email Both Operators');
  assert.ok(email.onError === 'continueRegularOutput');
  assert.ok(!/error\.message|execution\.error|\$json\.error/.test(email.parameters.jsonBody));
});
