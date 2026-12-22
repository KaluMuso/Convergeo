import { test } from "node:test";
import assert from "node:assert/strict";
import { handleWhatsAppOtp } from "./whatsapp_handler.ts";
import { resetWhatsAppOtpLimiter, whatsappOtpAllowed } from "./whatsapp_otp.ts";
import { selectOtpTransport } from "./transport.ts";

const env = {
  SMS_OTP_WHATSAPP_ENABLED: "true",
  WHATSAPP_SEND_ENABLED: "true",
  WHATSAPP_PROD_ALLOWLIST: "*",
  WHATSAPP_TOKEN: "t".repeat(20),
  WHATSAPP_PHONE_NUMBER_ID: "1431282673411399",
};
const ok = () => new Response("{}", { status: 200 });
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
  const r = await handleWhatsAppOtp("260971000099", "12345678", env, f);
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
    assert.equal((await handleWhatsAppOtp("+260971000098", code, env, f)).status, 200);
  }
  const r = await handleWhatsAppOtp("+260971000098", "44444444", env, f);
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
    const r = await handleWhatsAppOtp("+260971000097", "12345678", env, f);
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
    const r = await handleWhatsAppOtp("+260971000096", "12345678", e, f);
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
    const r = await handleWhatsAppOtp(p, "12345678", env, f);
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
    const r = await handleWhatsAppOtp(p, "12345678", env, ok);
    assert.equal(r.status, 400);
  }
});
