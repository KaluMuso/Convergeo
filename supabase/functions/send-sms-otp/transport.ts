const STAGING_SUPABASE_URL = "https://iyasmrmbcrvlfxpzescb.supabase.co";

/**
 * Sign-in code transport: "whatsapp" (official Cloud API authentication template, no SMS) or "at"
 * (Africa's Talking SMS, parked until paying customers). WAHA is never used for codes (D35).
 */
export function selectOtpTransport(
  env: Record<string, string | undefined>,
): "whatsapp" | "at" | "disabled" | "invalid" {
  const staging = env.SUPABASE_URL === STAGING_SUPABASE_URL;
  // Provider credentials alone never opt an environment into an outbound send.
  const selected = env.SMS_OTP_TRANSPORT || "disabled";
  if (selected === "whatsapp") return "whatsapp";
  if (selected === "at") return !staging || env.AT_ENVIRONMENT === "sandbox" ? "at" : "disabled";
  if (selected === "disabled") return "disabled";
  return "invalid";
}
