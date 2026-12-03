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
 * Where the code goes. A phone change (adding or switching a number) has the
 * pending number in `new_phone`; the code MUST go there, otherwise a user who
 * owns number A could confirm number B by receiving the code on A. A plain
 * phone sign-in has no pending change, so it uses `phone`. A stale pending
 * change only misroutes that same user's own sign-in code, never anyone else's.
 */
export function otpRecipient(user: SendSmsHookPayload["user"]): string {
  const target = (user.new_phone ?? "").trim() || (user.phone ?? "").trim();
  if (!target) {
    throw new Error("send-sms hook payload has no phone");
  }
  return target;
}
