const STAGING_SUPABASE_URL = "https://iyasmrmbcrvlfxpzescb.supabase.co";

/**
 * Sign-in code transport. Only Africa's Talking SMS exists here; WhatsApp OTP
 * (official Cloud API) is layered on top of "at". WAHA is never used for codes (D35).
 */
export function selectOtpTransport(
  env: Record<string, string | undefined>,
): "at" | "disabled" | "invalid" {
  const staging = env.SUPABASE_URL === STAGING_SUPABASE_URL;
  // Provider credentials alone never opt an environment into an outbound send.
  const selected = env.SMS_OTP_TRANSPORT || "disabled";
  if (selected === "at") return !staging || env.AT_ENVIRONMENT === "sandbox" ? "at" : "disabled";
  if (selected === "disabled") return "disabled";
  return "invalid";
}
