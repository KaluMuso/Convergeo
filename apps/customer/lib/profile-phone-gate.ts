/**
 * Add/change phone in Profile needs a working sign-in code channel: WhatsApp Cloud API
 * authentication template (SMS is parked until paying customers). Turn this on only after the
 * `send-sms-otp` WhatsApp transport passes on that environment. Fail closed: only the exact
 * string "true" turns the editor on. Server-only env, so flipping it needs a redeploy and never
 * ships to the browser.
 */
export function profilePhoneEditEnabled(
  env: Record<string, string | undefined> = process.env,
): boolean {
  return env.PROFILE_PHONE_EDIT_ENABLED === "true";
}
