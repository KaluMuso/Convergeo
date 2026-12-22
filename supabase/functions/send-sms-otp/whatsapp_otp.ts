// OTP over the official WhatsApp Cloud API (authentication template).
// Never WAHA (D35). Default OFF; email and Google sign-in are the fallback (SMS is parked).
import { maskPhoneTail } from "./logging.ts";

type Env = Record<string, string | undefined>;
export type WhatsAppOtpResult = { ok: true } | { ok: false; reason: string };

// Supabase Auth gives the send-sms hook 5 s in total. The database check and the Meta call share
// one budget of TOTAL_BUDGET_MS, so a slow database cannot push the whole request past the limit.
export const TOTAL_BUDGET_MS = 4_000;
const DB_FETCH_MS = 1_500;
const META_FETCH_MS = 2_500;
const MIN_META_MS = 500;
const DEFAULT_API_VERSION = "v23.0";
const DEFAULT_TEMPLATE = "otp_login";
const LIMIT_PER_WINDOW = 3;
const WINDOW_MS = 10 * 60_000;
const DEFAULT_DAILY_CAP = 200;
const recent = new Map<string, number[]>();

export function whatsappOtpEnabled(env: Env): boolean {
  // Explicit opt-in only; credentials alone never turn this on. WHATSAPP_SEND_ENABLED is the
  // same master kill switch the API uses, so one switch covers every WhatsApp send.
  return (
    env.SMS_OTP_WHATSAPP_ENABLED === "true" &&
    env.WHATSAPP_SEND_ENABLED === "true" &&
    Boolean(env.WHATSAPP_TOKEN || env.WHATSAPP_ACCESS_TOKEN) &&
    Boolean(env.WHATSAPP_PHONE_NUMBER_ID)
  );
}

/** Best-effort per-isolate limiter. Supabase Auth's own limits stay authoritative. */
export function whatsappOtpAllowed(phone: string, now = Date.now()): boolean {
  const hits = (recent.get(phone) ?? []).filter((t) => now - t < WINDOW_MS);
  if (hits.length >= LIMIT_PER_WINDOW) {
    recent.set(phone, hits);
    return false;
  }
  hits.push(now);
  recent.set(phone, hits);
  if (recent.size > 5_000) {
    // Drop only expired entries, so flooding with new numbers cannot reset live counters.
    for (const [key, times] of recent) {
      if (times.every((t) => now - t >= WINDOW_MS)) recent.delete(key);
    }
  }
  return true;
}

/**
 * Same fail-closed allowlist as the API: empty/unset = nobody. "*" (everyone) only counts for
 * sign-in codes when WHATSAPP_OTP_ALLOW_ALL=true is also set, so opening the notification
 * allowlist can never open sign-in codes by accident.
 */
export function whatsappOtpRecipientAllowed(to: string, env: Env): boolean {
  const items = (env.WHATSAPP_PROD_ALLOWLIST ?? "")
    .split(",")
    .map((v) => v.trim())
    .filter(Boolean);
  if (items.includes("*") && env.WHATSAPP_OTP_ALLOW_ALL === "true") return true;
  const digits = to.replace(/\D/g, "");
  return digits.length > 0 && items.some((v) => v.replace(/\D/g, "") === digits);
}

export type OtpSlot = "ok" | "number_limit" | "daily_cap" | "error";

async function hashPhone(to: string, key: string): Promise<string> {
  const enc = new TextEncoder();
  const k = await crypto.subtle.importKey(
    "raw",
    enc.encode(key),
    { name: "HMAC", hash: "SHA-256" },
    false,
    ["sign"],
  );
  const sig = new Uint8Array(await crypto.subtle.sign("HMAC", k, enc.encode(to)));
  return Array.from(sig, (b) => b.toString(16).padStart(2, "0")).join("");
}

/**
 * Database-backed limit shared by every function instance (per number and a global daily cap).
 * Fails closed: if the database cannot answer, no code is sent. Only an HMAC of the number is stored.
 */
export async function acquireWhatsAppOtpSlot(
  to: string,
  env: Env,
  fetchImpl: typeof fetch,
  timeoutMs = DB_FETCH_MS,
): Promise<OtpSlot> {
  const url = env.SUPABASE_URL;
  const key = env.SUPABASE_SERVICE_ROLE_KEY;
  if (!url || !key) return "error";
  const dailyCap = Number.parseInt(env.WHATSAPP_OTP_DAILY_CAP ?? "", 10);
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), Math.min(timeoutMs, DB_FETCH_MS));
  try {
    const res = await fetchImpl(`${url.replace(/\/$/, "")}/rest/v1/rpc/whatsapp_otp_try_acquire`, {
      method: "POST",
      headers: { apikey: key, Authorization: `Bearer ${key}`, "Content-Type": "application/json" },
      body: JSON.stringify({
        p_phone_hash: await hashPhone(to, key),
        p_per_number: LIMIT_PER_WINDOW,
        p_window_seconds: WINDOW_MS / 1000,
        p_daily_cap: Number.isFinite(dailyCap) && dailyCap > 0 ? dailyCap : DEFAULT_DAILY_CAP,
      }),
      signal: controller.signal,
    });
    if (!res.ok) return "error";
    const out = await res.json();
    return out === "ok" || out === "number_limit" || out === "daily_cap" ? out : "error";
  } catch {
    return "error";
  } finally {
    clearTimeout(timer);
  }
}

export function resetWhatsAppOtpLimiter(): void {
  recent.clear();
}

export function buildWhatsAppOtpBody(to: string, otp: string, env: Env) {
  return {
    messaging_product: "whatsapp",
    recipient_type: "individual",
    to: to.replace(/^\+/, ""),
    type: "template",
    template: {
      name: env.WHATSAPP_OTP_TEMPLATE || DEFAULT_TEMPLATE,
      language: { code: env.WHATSAPP_OTP_LANGUAGE || "en" },
      components: [
        { type: "body", parameters: [{ type: "text", text: otp }] },
        {
          type: "button",
          sub_type: "url",
          index: "0",
          parameters: [{ type: "text", text: otp }],
        },
      ],
    },
  };
}

export async function sendWhatsAppOtp(
  to: string,
  otp: string,
  env: Env,
  fetchImpl: typeof fetch,
  timeoutMs = META_FETCH_MS,
): Promise<WhatsAppOtpResult> {
  const token = env.WHATSAPP_TOKEN || env.WHATSAPP_ACCESS_TOKEN;
  const phoneId = env.WHATSAPP_PHONE_NUMBER_ID;
  if (!token || !phoneId || !/^\d+$/.test(phoneId)) return { ok: false, reason: "not_configured" };
  const version = env.WHATSAPP_API_VERSION || DEFAULT_API_VERSION;
  const url = `https://graph.facebook.com/${version}/${phoneId}/messages`;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), Math.min(timeoutMs, META_FETCH_MS));
  try {
    const res = await fetchImpl(url, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
      body: JSON.stringify(buildWhatsAppOtpBody(to, otp, env)),
      signal: controller.signal,
    });
    if (!res.ok) return { ok: false, reason: `http_${res.status}` };
    return { ok: true };
  } catch {
    return { ok: false, reason: "network" };
  } finally {
    clearTimeout(timer);
  }
}

/** Time left for the Meta call once the database check is done, or 0 if too little remains. */
export function metaTimeLeftMs(startedAt: number, now = Date.now()): number {
  const left = TOTAL_BUDGET_MS - (now - startedAt);
  return left >= MIN_META_MS ? Math.min(left, META_FETCH_MS) : 0;
}

export function maskedRecipient(to: string): string {
  return maskPhoneTail(to);
}
