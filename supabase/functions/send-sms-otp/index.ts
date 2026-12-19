import { resolveAtClientConfig, sendAtSms } from "./at_client.ts";
import { buildPermanentHookFailure, buildRetryableHookFailure } from "./hook_response.ts";
import { buildOtpMessage, otpRecipient, verifySendSmsHook } from "./hook.ts";
import { logSmsOtpEvent } from "./logging.ts";
import { formatPhoneForAt } from "./phone.ts";
import { selectOtpTransport, sendWahaOtp } from "./waha_transport.ts";
import {
  maskedRecipient,
  sendWhatsAppOtp,
  whatsappOtpAllowed,
  whatsappOtpEnabled,
  whatsappOtpRecipientAllowed,
} from "./whatsapp_otp.ts";

type HandlerDeps = {
  fetchImpl?: typeof fetch;
  env?: Record<string, string | undefined>;
};

function readEnv(key: string, env: Record<string, string | undefined>): string | undefined {
  return env[key] ?? Deno.env.get(key);
}

export async function handleSendSmsOtp(req: Request, deps: HandlerDeps = {}): Promise<Response> {
  if (req.method !== "POST") {
    return new Response(JSON.stringify({ error: "method not allowed" }), {
      status: 405,
      headers: { "Content-Type": "application/json" },
    });
  }

  const env = deps.env ?? Deno.env.toObject();
  const payload = await req.text();
  const headers = Object.fromEntries(req.headers);

  let hookPayload;
  try {
    const hookSecret = readEnv("SEND_SMS_HOOK_SECRET", env);
    if (!hookSecret) {
      throw new Error("SEND_SMS_HOOK_SECRET is not configured");
    }
    hookPayload = verifySendSmsHook(payload, headers, hookSecret);
  } catch {
    logSmsOtpEvent("hook_signature_rejected", {
      provider_outcome: "invalid_signature",
    });
    return new Response(
      JSON.stringify({
        error: { http_code: 401, message: "Invalid hook signature" },
      }),
      { status: 401, headers: { "Content-Type": "application/json" } },
    );
  }

  const transport = selectOtpTransport(env);
  if (transport === "waha") {
    const result = await sendWahaOtp(hookPayload, req.headers, env, deps.fetchImpl ?? fetch);
    if (result.ok) {
      return new Response(JSON.stringify({}), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }
    return new Response(
      JSON.stringify({
        error: {
          http_code: result.status,
          message: "OTP delivery unavailable",
        },
      }),
      {
        status: result.status,
        headers: { "Content-Type": "application/json" },
      },
    );
  }
  if (transport === "disabled") {
    return new Response(
      JSON.stringify({
        error: { http_code: 503, message: "OTP transport disabled" },
      }),
      {
        status: 503,
        headers: { "Content-Type": "application/json" },
      },
    );
  }
  if (transport !== "at") {
    return new Response(
      JSON.stringify({
        error: { http_code: 500, message: "Invalid OTP transport" },
      }),
      {
        status: 500,
        headers: { "Content-Type": "application/json" },
      },
    );
  }

  const apiKey = readEnv("AT_API_KEY", env);
  const username = readEnv("AT_USERNAME", env);
  const senderId = readEnv("AT_SENDER_ID", env);

  if (!apiKey || !username || !senderId) {
    logSmsOtpEvent("at_credentials_missing", {
      provider_outcome: "missing_at_credentials",
    });
    return new Response(
      JSON.stringify({
        error: {
          http_code: 500,
          message: "Africa's Talking credentials are not configured",
        },
      }),
      { status: 500, headers: { "Content-Type": "application/json" } },
    );
  }

  let atEnvironment;
  try {
    ({ environment: atEnvironment } = resolveAtClientConfig(env));
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error);
    logSmsOtpEvent("at_environment_invalid", {
      provider_outcome: "invalid_at_environment",
    });
    return new Response(
      JSON.stringify({
        error: {
          http_code: 500,
          message,
        },
      }),
      { status: 500, headers: { "Content-Type": "application/json" } },
    );
  }

  let to: string;
  try {
    to = formatPhoneForAt(otpRecipient(hookPayload.user));
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error);
    logSmsOtpEvent("phone_format_rejected", {
      at_environment: atEnvironment,
      provider_outcome: "invalid_phone",
    });
    return new Response(
      JSON.stringify({
        error: {
          http_code: 400,
          message: `Invalid phone number: ${message}`,
        },
      }),
      { status: 400, headers: { "Content-Type": "application/json" } },
    );
  }

  // WhatsApp (official Cloud API only) AND SMS. The Cloud API answers 200 for numbers that are not
  // on WhatsApp and only fails later via the status webhook (131026), so a 200 is not delivery.
  // SMS is therefore always sent too; the code is never stored for a later webhook fallback.
  let whatsappAccepted = false;
  if (whatsappOtpEnabled(env) && whatsappOtpRecipientAllowed(to, env)) {
    if (!whatsappOtpAllowed(to)) {
      logSmsOtpEvent("whatsapp_otp_rate_limited", { to_tail: maskedRecipient(to) });
    } else {
      const wa = await sendWhatsAppOtp(to, hookPayload.sms.otp, env, deps.fetchImpl ?? fetch);
      whatsappAccepted = wa.ok;
      logSmsOtpEvent(wa.ok ? "whatsapp_otp_accepted" : "whatsapp_otp_failed", {
        to_tail: maskedRecipient(to),
        provider_outcome: wa.ok ? "accepted" : wa.reason,
      });
    }
  }

  const result = await sendAtSms(
    {
      to,
      message: buildOtpMessage(hookPayload.sms.otp),
      from: senderId,
      username,
      apiKey,
      environment: atEnvironment,
    },
    deps.fetchImpl ?? fetch,
  );

  if (result.ok || whatsappAccepted) {
    return new Response(null, { status: 200 });
  }

  if (result.retryable) {
    return buildRetryableHookFailure(result);
  }

  return buildPermanentHookFailure(result);
}

if (import.meta.main) {
  Deno.serve((req) => handleSendSmsOtp(req));
}
