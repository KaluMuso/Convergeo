import { Webhook } from "https://esm.sh/standardwebhooks@1.0.0";

export type SendSmsHookPayload = {
  user: { phone?: string | null; new_phone?: string | null };
  sms: { otp: string };
};

export function normalizeHookSecret(raw: string | undefined): string {
  if (!raw) {
    throw new Error("SEND_SMS_HOOK_SECRET is not configured");
  }
  return raw.replace(/^v\d+,whsec_/, "");
}

export function verifySendSmsHook(
  payload: string,
  headers: Record<string, string>,
  rawSecret: string,
): SendSmsHookPayload {
  const secret = normalizeHookSecret(rawSecret);
  const wh = new Webhook(secret);
  return wh.verify(payload, headers) as SendSmsHookPayload;
}

export function buildOtpMessage(otp: string): string {
  return `Your Vergeo5 code is ${otp}`;
}

/**
 * Where the code goes. A phone sign-in has `phone`. An email/Google account with
 * no phone adding one (phone change) has an empty `phone` and the pending number
 * in `new_phone`. `phone` wins when set so a stale pending change can never
 * redirect a later sign-in code.
 */
export function otpRecipient(user: SendSmsHookPayload["user"]): string {
  const target = (user.phone ?? "").trim() || (user.new_phone ?? "").trim();
  if (!target) {
    throw new Error("send-sms hook payload has no phone");
  }
  return target;
}
