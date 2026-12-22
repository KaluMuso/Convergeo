import { test } from "node:test";
import assert from "node:assert/strict";
import {
  buildWhatsAppOtpBody,
  resetWhatsAppOtpLimiter,
  sendWhatsAppOtp,
  whatsappOtpAllowed,
  whatsappOtpEnabled,
  whatsappOtpRecipientAllowed,
} from "./whatsapp_otp.ts";

const env = {
  SMS_OTP_WHATSAPP_ENABLED: "true",
  WHATSAPP_SEND_ENABLED: "true",
  WHATSAPP_PROD_ALLOWLIST: "*",
  WHATSAPP_TOKEN: "t".repeat(20),
  WHATSAPP_PHONE_NUMBER_ID: "1431282673411399",
};

test("default off; needs flag, token and phone number id", () => {
  assert.equal(whatsappOtpEnabled({}), false);
  assert.equal(whatsappOtpEnabled({ ...env, SMS_OTP_WHATSAPP_ENABLED: undefined }), false);
  assert.equal(whatsappOtpEnabled({ ...env, SMS_OTP_WHATSAPP_ENABLED: "TRUE" }), false);
  assert.equal(whatsappOtpEnabled({ ...env, WHATSAPP_SEND_ENABLED: undefined }), false);
  assert.equal(whatsappOtpEnabled({ ...env, WHATSAPP_SEND_ENABLED: "false" }), false);
  assert.equal(whatsappOtpEnabled({ ...env, WHATSAPP_TOKEN: undefined }), false);
  assert.equal(whatsappOtpEnabled({ ...env, WHATSAPP_PHONE_NUMBER_ID: undefined }), false);
  assert.equal(whatsappOtpEnabled(env), true);
  assert.equal(whatsappOtpEnabled({ ...env, WHATSAPP_TOKEN: undefined, WHATSAPP_ACCESS_TOKEN: "x" }), true);
});

test("template body carries code in body and url button, number without plus", () => {
  const b = buildWhatsAppOtpBody("+260971000099", "12345678", env);
  assert.equal(b.to, "260971000099");
  assert.equal(b.template.name, "otp_login");
  assert.equal(b.template.components[0].parameters[0].text, "12345678");
  assert.equal(b.template.components[1].sub_type, "url");
  assert.equal(b.template.components[1].parameters[0].text, "12345678");
});

test("success posts to the Cloud API with bearer token", async () => {
  let seen;
  const f = async (url, init) => { seen = { url, init }; return new Response("{}", { status: 200 }); };
  const r = await sendWhatsAppOtp("+260971000099", "1234", env, f);
  assert.deepEqual(r, { ok: true });
  assert.equal(seen.url, "https://graph.facebook.com/v23.0/1431282673411399/messages");
  assert.equal(seen.init.headers.Authorization, `Bearer ${env.WHATSAPP_TOKEN}`);
});

test("non-2xx, network error and missing config all report failure without leaking secrets", async () => {
  const bad = await sendWhatsAppOtp("+260971000099", "1234", env, async () => new Response("no", { status: 400 }));
  assert.deepEqual(bad, { ok: false, reason: "http_400" });
  const net = await sendWhatsAppOtp("+260971000099", "1234", env, async () => { throw new Error("boom"); });
  assert.deepEqual(net, { ok: false, reason: "network" });
  const cfg = await sendWhatsAppOtp("+260971000099", "1234", {}, async () => new Response("{}"));
  assert.deepEqual(cfg, { ok: false, reason: "not_configured" });
  const badId = await sendWhatsAppOtp("+260971000099", "1234", { ...env, WHATSAPP_PHONE_NUMBER_ID: "../x" }, async () => new Response("{}"));
  assert.equal(badId.ok, false);
});

test("limiter allows 3 per 10 minutes per phone", () => {
  resetWhatsAppOtpLimiter();
  const t = 1_800_000_000_000;
  assert.equal(whatsappOtpAllowed("+260971000099", t), true);
  assert.equal(whatsappOtpAllowed("+260971000099", t + 1), true);
  assert.equal(whatsappOtpAllowed("+260971000099", t + 2), true);
  assert.equal(whatsappOtpAllowed("+260971000099", t + 3), false);
  assert.equal(whatsappOtpAllowed("+260971000098", t + 3), true);
  assert.equal(whatsappOtpAllowed("+260971000099", t + 10 * 60_000 + 5), true);
});

test("allowlist is fail closed and matches digits", () => {
  assert.equal(whatsappOtpRecipientAllowed("+260971000099", {}), false);
  assert.equal(whatsappOtpRecipientAllowed("+260971000099", { WHATSAPP_PROD_ALLOWLIST: "" }), false);
  assert.equal(whatsappOtpRecipientAllowed("+260971000099", { WHATSAPP_PROD_ALLOWLIST: "260971000099" }), true);
  assert.equal(whatsappOtpRecipientAllowed("+260971000098", { WHATSAPP_PROD_ALLOWLIST: "260971000099" }), false);
  assert.equal(whatsappOtpRecipientAllowed("+260971000098", { WHATSAPP_PROD_ALLOWLIST: "*", WHATSAPP_OTP_ALLOW_ALL: "true" }), true);
  assert.equal(whatsappOtpRecipientAllowed("+260971000098", { WHATSAPP_PROD_ALLOWLIST: "*" }), false);
});
