import { test } from "node:test";
import assert from "node:assert/strict";
import { handleWhatsAppOtp } from "./whatsapp_handler.ts";
import { TOTAL_BUDGET_MS, metaTimeLeftMs, resetWhatsAppOtpLimiter, whatsappOtpAllowed } from "./whatsapp_otp.ts";
import { selectOtpTransport } from "./transport.ts";

const env = {
  SMS_OTP_WHATSAPP_ENABLED: "true",
  WHATSAPP_SEND_ENABLED: "true",
  WHATSAPP_PROD_ALLOWLIST: "*",
  WHATSAPP_OTP_ALLOW_ALL: "true",
  SUPABASE_URL: "https://example.supabase.co",
  SUPABASE_SERVICE_ROLE_KEY: "s".repeat(40),
  WHATSAPP_TOKEN: "t".repeat(20),
  WHATSAPP_PHONE_NUMBER_ID: "1431282673411399",
};
const ok = () => new Response("{}", { status: 200 });
const wrap = (f, slot = "ok") => async (u, init) =>
  String(u).includes("/rest/v1/rpc/whatsapp_otp_try_acquire")
    ? new Response(JSON.stringify(slot), { status: 200 })
    : f(u, init);
const body = async (r) => (await r.text() ? JSON.parse(await r.clone().text()) : null);

test("whatsapp transport is selected explicitly and needs no SMS credentials", () => {
  assert.equal(selectOtpTransport({ SMS_OTP_TRANSPORT: "whatsapp" }), "whatsapp");
  assert.equal(selectOtpTransport({}), "disabled");
  assert.equal(selectOtpTransport({ SMS_OTP_TRANSPORT: "waha" }), "invalid");
});

test("first phone: sends the template to the number and never calls SMS", async () => {
  resetWhatsAppOtpLimiter();
  const urls = [];
  const f = async (u, init) => { urls.push([String(u), JSON.parse(init.body)]); return ok(); };
  const r = await handleWhatsAppOtp("260971000099", "12345678", env, wrap(f));
  assert.equal(r.status, 200);
  assert.equal(r.headers.get("content-type"), "application/json"); // Auth rejects a hook reply without it
  assert.equal(urls.length, 1);
  assert.match(urls[0][0], /graph\.facebook\.com\/.*\/1431282673411399\/messages$/);
  assert.equal(urls[0][1].to, "260971000099");
  assert.equal(urls[0][1].template.components[1].parameters[0].text, "12345678");
});

test("resend sends a fresh code; the fourth in ten minutes is limited with a clear message", async () => {
  resetWhatsAppOtpLimiter();
  let n = 0;
  const f = async () => { n += 1; return ok(); };
  for (const code of ["11111111", "22222222", "33333333"]) {
    assert.equal((await handleWhatsAppOtp("+260971000098", code, env, wrap(f))).status, 200);
  }
  const r = await handleWhatsAppOtp("+260971000098", "44444444", env, wrap(f));
  assert.equal(r.status, 429);
  assert.match((await r.json()).error.message, /email or Google/);
  assert.equal(n, 3);
});

test("Meta failure and timeout give a clear message pointing to email or Google, not retryable", async () => {
  for (const f of [
    async () => new Response("{}", { status: 400 }),
    async () => new Response("{}", { status: 500 }),
    async () => { throw new Error("boom"); },
  ]) {
    resetWhatsAppOtpLimiter();
    const r = await handleWhatsAppOtp("+260971000097", "12345678", env, wrap(f));
    assert.equal(r.status, 400);
    const j = await r.json();
    assert.match(j.error.message, /could not send the code on WhatsApp/);
    assert.match(j.error.message, /email or Google/);
    assert.equal(j.error.retryable, false);
    assert.equal(JSON.stringify(j).includes("12345678"), false);
  }
});

test("switched off or not on the allowlist: clear 503, nothing is sent", async () => {
  resetWhatsAppOtpLimiter();
  let n = 0;
  const f = async () => { n += 1; return ok(); };
  for (const e of [{ ...env, SMS_OTP_WHATSAPP_ENABLED: undefined }, { ...env, WHATSAPP_PROD_ALLOWLIST: "260970000000" }]) {
    const r = await handleWhatsAppOtp("+260971000096", "12345678", e, wrap(f));
    assert.equal(r.status, 503);
    assert.match((await r.json()).error.message, /email or Google/);
  }
  assert.equal(n, 0);
});

test("non-Zambian or non-mobile numbers are refused before anything is sent", async () => {
  resetWhatsAppOtpLimiter();
  let n = 0;
  const f = async () => { n += 1; return ok(); };
  for (const p of ["+14155550123", "+27821234567", "+260211123456", "+26097100009", "+2609710000999"]) {
    const r = await handleWhatsAppOtp(p, "12345678", env, wrap(f));
    assert.equal(r.status, 400, p);
    assert.match((await r.json()).error.message, /Zambian mobile.*email or Google/);
  }
  assert.equal(n, 0);
});

test("a flood of new numbers cannot reset a live counter", () => {
  resetWhatsAppOtpLimiter();
  const t = 1_800_000_000_000;
  for (let i = 0; i < 3; i++) whatsappOtpAllowed("+260971000001", t + i);
  for (let i = 0; i < 5_100; i++) whatsappOtpAllowed(`+2609${String(i).padStart(8, "0")}`, t + 10);
  assert.equal(whatsappOtpAllowed("+260971000001", t + 20), false);
});

test("missing or malformed phone is a 400", async () => {
  for (const p of [null, "", "abc"]) {
    const r = await handleWhatsAppOtp(p, "12345678", env, wrap(ok));
    assert.equal(r.status, 400);
  }
});

test("database limit: per-number block is 429, daily cap and DB errors fail closed and send nothing", async () => {
  for (const [slot, status] of [["number_limit", 429], ["daily_cap", 503]]) {
    resetWhatsAppOtpLimiter();
    let sent = 0;
    const f = async () => { sent += 1; return ok(); };
    const r = await handleWhatsAppOtp("+260971000090", "12345678", env, wrap(f, slot));
    assert.equal(r.status, status);
    assert.match((await r.json()).error.message, /email or Google/);
    assert.equal(sent, 0);
  }
  for (const broken of [
    async () => new Response("oops", { status: 500 }),
    async () => { throw new Error("db down"); },
    async () => new Response('"weird"', { status: 200 }),
  ]) {
    resetWhatsAppOtpLimiter();
    const r = await handleWhatsAppOtp("+260971000091", "12345678", env, broken);
    assert.equal(r.status, 503);
  }
  resetWhatsAppOtpLimiter();
  const r = await handleWhatsAppOtp("+260971000092", "12345678", { ...env, SUPABASE_SERVICE_ROLE_KEY: undefined }, wrap(ok));
  assert.equal(r.status, 503);
});

test("the database only ever sees a keyed hash of the number, never the number", async () => {
  resetWhatsAppOtpLimiter();
  let seen = "";
  const f = async (u, init) => {
    if (String(u).includes("/rpc/")) { seen = init.body; return new Response('"ok"', { status: 200 }); }
    return ok();
  };
  await handleWhatsAppOtp("+260971000093", "12345678", env, f);
  assert.equal(seen.includes("260971000093"), false);
  assert.match(JSON.parse(seen).p_phone_hash, /^[0-9a-f]{64}$/);
});

test("allowlist * opens sign-in codes only with WHATSAPP_OTP_ALLOW_ALL=true; 503 text is generic", async () => {
  resetWhatsAppOtpLimiter();
  const r = await handleWhatsAppOtp("+260971000094", "12345678", { ...env, WHATSAPP_OTP_ALLOW_ALL: undefined }, wrap(ok));
  assert.equal(r.status, 503);
  assert.doesNotMatch((await r.json()).error.message, /this number/);
});

// A fetch that never answers on its own and only ends when the caller aborts it, like a stalled network.
const hangs = (init) => new Promise((_, reject) => {
  init.signal.addEventListener("abort", () => reject(new Error("aborted")));
});

test("Meta time left shrinks with what the database check used; too little left means no Meta call", () => {
  assert.equal(TOTAL_BUDGET_MS < 5_000, true); // Auth's hook limit is 5 s
  assert.equal(metaTimeLeftMs(1_000, 1_000), 2_500);
  assert.equal(metaTimeLeftMs(1_000, 2_500), 2_500);
  assert.equal(metaTimeLeftMs(1_000, 3_000), 2_000);
  assert.equal(metaTimeLeftMs(1_000, 4_700), 0); // 300 ms left is below the 500 ms floor
  assert.equal(metaTimeLeftMs(1_000, 6_000), 0);
});

test("a stalled database and a stalled Meta together stay inside Auth's 5 s hook limit", async () => {
  resetWhatsAppOtpLimiter();
  // Database answers just before its own timeout, then Meta stalls until aborted.
  const f = async (u, init) => {
    if (String(u).includes("/rest/v1/rpc/")) {
      await new Promise((r) => setTimeout(r, 1_400));
      return new Response('"ok"', { status: 200 });
    }
    return hangs(init);
  };
  const t0 = Date.now();
  const r = await handleWhatsAppOtp("+260971000080", "12345678", env, f);
  const took = Date.now() - t0;
  assert.equal(r.status, 400);
  assert.match((await r.json()).error.message, /email or Google/);
  assert.ok(took < 4_500, `took ${took} ms`);
});

test("a database that never answers is cut off early and nothing is sent to Meta", async () => {
  resetWhatsAppOtpLimiter();
  let metaCalls = 0;
  const f = async (u, init) => {
    if (String(u).includes("/rest/v1/rpc/")) return hangs(init);
    metaCalls += 1;
    return ok();
  };
  const t0 = Date.now();
  const r = await handleWhatsAppOtp("+260971000081", "12345678", env, f);
  const took = Date.now() - t0;
  assert.equal(r.status, 503);
  assert.equal(metaCalls, 0);
  assert.ok(took < 2_500, `took ${took} ms`);
});
