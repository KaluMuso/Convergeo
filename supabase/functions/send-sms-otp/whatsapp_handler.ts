// WhatsApp-only sign-in code for the send-sms hook (no SMS). Official Cloud API only (D35).
// Kept free of Deno-only imports so node:test can cover it.
import { logSmsOtpEvent } from "./logging.ts";
import { formatPhoneForAt } from "./phone.ts";
import {
  acquireWhatsAppOtpSlot,
  maskedRecipient,
  metaTimeLeftMs,
  sendWhatsAppOtp,
  whatsappOtpAllowed,
  whatsappOtpEnabled,
  whatsappOtpRecipientAllowed,
} from "./whatsapp_otp.ts";

const USE_OTHER_METHOD = "Use email or Google to sign in instead.";

// Supabase Auth only passes a hook's message on to the app when the hook answers HTTP 200 (or 202)
// with a JSON body {"error":{"http_code","message"}}. Any other status makes Auth drop the body
// and show a generic 500. So failures are sent as 200 with the error object; http_code is the
// status the app will see.
function jsonError(httpCode: number, message: string): Response {
  return new Response(
    JSON.stringify({ error: { http_code: httpCode, message } }),
    { status: 200, headers: { "Content-Type": "application/json" } },
  );
}

/**
 * Every failure returns a plain message that Supabase Auth hands to the app, which points the
 * person at email or Google sign-in. None is marked retryable: re-sending a template on a timeout
 * could deliver two codes. A Cloud API 200 only means "accepted"; later delivery failures (for
 * example a number that is not on WhatsApp) arrive on the status webhook.
 */
export async function handleWhatsAppOtp(
  recipient: string | null,
  otp: string,
  env: Record<string, string | undefined>,
  fetchImpl: typeof fetch,
  clock: () => number = Date.now,
): Promise<Response> {
  let to: string;
  try {
    to = formatPhoneForAt(recipient ?? "");
  } catch {
    logSmsOtpEvent("phone_format_rejected", { provider_outcome: "invalid_phone" });
    return jsonError(400, "That phone number does not look right. Check it and try again.");
  }
  // Zambian mobile numbers only: stops a WhatsApp version of SMS pumping (international auth rates)
  // once the allowlist opens up, including direct signInWithOtp calls that skip the API checks.
  if (!/^\+260[79]\d{8}$/.test(to)) {
    logSmsOtpEvent("whatsapp_otp_non_zm_number", { to_tail: maskedRecipient(to) });
    return jsonError(400, `WhatsApp codes only work for Zambian mobile numbers. ${USE_OTHER_METHOD}`);
  }
  if (!whatsappOtpEnabled(env) || !whatsappOtpRecipientAllowed(to, env)) {
    logSmsOtpEvent("whatsapp_otp_unavailable", { to_tail: maskedRecipient(to) });
    return jsonError(503, `WhatsApp codes are not available right now. ${USE_OTHER_METHOD}`);
  }
  if (!whatsappOtpAllowed(to)) {
    logSmsOtpEvent("whatsapp_otp_rate_limited", { to_tail: maskedRecipient(to) });
    return jsonError(429, "Too many codes requested. Wait a few minutes, or use email or Google.");
  }
  const startedAt = clock();
  const slot = await acquireWhatsAppOtpSlot(to, env, fetchImpl);
  if (slot !== "ok") {
    logSmsOtpEvent("whatsapp_otp_limit_blocked", { to_tail: maskedRecipient(to), provider_outcome: slot });
    if (slot === "number_limit") {
      return jsonError(429, "Too many codes requested. Wait a few minutes, or use email or Google.");
    }
    return jsonError(503, `WhatsApp codes are not available right now. ${USE_OTHER_METHOD}`);
  }
  const metaMs = metaTimeLeftMs(startedAt, clock());
  if (metaMs === 0) {
    // Not enough of Auth's 5 s hook window left to try Meta; fail cleanly instead of timing out.
    logSmsOtpEvent("whatsapp_otp_failed", { to_tail: maskedRecipient(to), provider_outcome: "budget_exhausted" });
    return jsonError(400, `We could not send the code on WhatsApp. ${USE_OTHER_METHOD}`);
  }
  const wa = await sendWhatsAppOtp(to, otp, env, fetchImpl, metaMs);
  logSmsOtpEvent(wa.ok ? "whatsapp_otp_accepted" : "whatsapp_otp_failed", {
    to_tail: maskedRecipient(to),
    provider_outcome: wa.ok ? "accepted" : wa.reason,
  });
  if (wa.ok) return new Response("{}", { status: 200, headers: { "Content-Type": "application/json" } });
  return jsonError(400, `We could not send the code on WhatsApp. ${USE_OTHER_METHOD}`);
}
