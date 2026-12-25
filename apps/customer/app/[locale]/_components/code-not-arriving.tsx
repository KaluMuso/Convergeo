import { isPhoneOtpEnabled } from "@vergeo/auth/phone-otp";

/**
 * The "Send us Hi" link, to the WhatsApp Cloud API *sending* number (not the support number).
 * Null while phone sign-in is off or NEXT_PUBLIC_WHATSAPP_SENDER is unset.
 */
export function getWhatsappSayHiLink(): string | null {
  if (!isPhoneOtpEnabled()) {
    return null;
  }
  // Direct access so Next.js inlines the value into the client bundle.
  const digits = (process.env.NEXT_PUBLIC_WHATSAPP_SENDER ?? "").replace(/[^0-9]/g, "");
  return digits ? `https://wa.me/${digits}?text=Hi` : null;
}

type CodeNotArrivingProps = {
  hint?: string;
  linkLabel?: string;
  /** Email or Google, for buyers who are not already signed in that way. */
  other?: { href: string; label?: string };
};

/** Help for a code that has not arrived, in order: resend advice, "Send us Hi", email or Google. */
export function CodeNotArriving({ hint, linkLabel, other }: CodeNotArrivingProps) {
  if (!isPhoneOtpEnabled() || !hint) {
    return null;
  }
  const href = getWhatsappSayHiLink();
  return (
    <div className="flex flex-col items-center gap-1 text-center" data-testid="code-not-arriving">
      <p className="font-body text-sm text-text-2">{hint}</p>
      {href && linkLabel ? (
        <a
          href={href}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex min-h-11 items-center font-body text-sm font-semibold text-primary underline underline-offset-2"
        >
          {linkLabel}
        </a>
      ) : null}
      {other?.label ? (
        <a
          href={other.href}
          className="inline-flex min-h-11 items-center font-body text-sm text-primary underline underline-offset-2"
        >
          {other.label}
        </a>
      ) : null}
    </div>
  );
}
