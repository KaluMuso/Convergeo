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
 * Where the code goes. For a phone change (email/Google account adding a
 * number) GoTrue keeps the pending number in `new_phone` and `phone` is empty
 * or the old number; a plain phone sign-in has only `phone`.
 */
export function otpRecipient(user: SendSmsHookPayload["user"]): string {
  const target = (user.new_phone ?? "").trim() || (user.phone ?? "").trim();
  if (!target) {
    throw new Error("send-sms hook payload has no phone");
  }
  return target;
}
