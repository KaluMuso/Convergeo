/** Support contact configuration, resolved from env (NEXT_PUBLIC_SUPPORT_WHATSAPP). */

/**
 * Digits-only support number for wa.me / tel links, from `NEXT_PUBLIC_SUPPORT_WHATSAPP`
 * (E.164, e.g. "+260XXXXXXXXX"; set per environment in Vercel). No built-in fallback in any
 * environment: when unset this returns `null` and callers hide the call/WhatsApp buttons.
 */
export function getSupportWhatsappNumber(): string | null {
  const digits = (process.env.NEXT_PUBLIC_SUPPORT_WHATSAPP ?? "").replace(/[^0-9]/g, "");
  return digits || null;
}

/** Display form of the configured support number ("+260XXXXXXXXX"), or `null`. */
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
