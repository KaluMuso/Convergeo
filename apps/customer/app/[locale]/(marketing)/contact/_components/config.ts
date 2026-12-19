/** Support contact configuration, resolved from env (NEXT_PUBLIC_SUPPORT_WHATSAPP). */

/** Pilot line when env is unset in dev/preview only (King, Dec 2026). */
const PILOT_SUPPORT_WHATSAPP_MSISDN = "260761359005";

function allowPilotSupportWhatsappFallback(): boolean {
  if ((process.env.NEXT_PUBLIC_SUPPORT_WHATSAPP ?? "").replace(/[^0-9]/g, "")) {
    return false;
  }
  if (process.env.NODE_ENV === "development") {
    return true;
  }
  const vercelEnv = process.env.VERCEL_ENV;
  return vercelEnv === "preview" || vercelEnv === "development";
}

/**
 * Digits-only support number for wa.me / tel links. Uses `NEXT_PUBLIC_SUPPORT_WHATSAPP`
 * when set; otherwise the pilot default in dev/preview only. Production with no env stays hidden.
 */
export function getSupportWhatsappNumber(): string | null {
  const digits = (process.env.NEXT_PUBLIC_SUPPORT_WHATSAPP ?? "").replace(/[^0-9]/g, "");
  if (digits) {
    return digits;
  }
  if (allowPilotSupportWhatsappFallback()) {
    return PILOT_SUPPORT_WHATSAPP_MSISDN;
  }
  return null;
}

/** Display form of the configured support number ("+260761359005"), or `null`. */
export function getSupportPhoneDisplay(): string | null {
  const digits = getSupportWhatsappNumber();
  return digits ? `+${digits}` : null;
}

/** `tel:` href for the support line, or `null` when unconfigured. */
export function getSupportPhoneTelHref(): string | null {
  const display = getSupportPhoneDisplay();
  return display ? `tel:${display}` : null;
}

/** Build a wa.me deep link with an optional prefilled message; `null` when unconfigured. */
export function buildWhatsappLink(prefill?: string): string | null {
  const number = getSupportWhatsappNumber();
  if (!number) {
    return null;
  }
  const base = `https://wa.me/${number}`;
  return prefill ? `${base}?text=${encodeURIComponent(prefill)}` : base;
}

const FALLBACK_SUPPORT_EMAIL = "support@vergeo5.com";

/** Customer support mailbox (NEXT_PUBLIC_SUPPORT_EMAIL, default support@vergeo5.com). */
export function getSupportEmail(): string {
  const raw = process.env.NEXT_PUBLIC_SUPPORT_EMAIL?.trim();
  return raw && /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(raw) ? raw : FALLBACK_SUPPORT_EMAIL;
}
