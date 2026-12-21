/**
 * Add/change phone in Profile needs an SMS provider (Africa's Talking, blocked on
 * PACRA renewal). Fail closed: only the exact string "true" turns the editor on.
 * Server-only env, so flipping it needs a redeploy and never ships to the browser.
 */
export function profilePhoneEditEnabled(
  env: Record<string, string | undefined> = process.env,
): boolean {
  return env.PROFILE_PHONE_EDIT_ENABLED === "true";
}
