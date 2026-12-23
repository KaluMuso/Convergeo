import { WhatsappIcon } from "./whatsapp-icon";

export type SupportChannelLinksProps = {
  phoneHref: string | null;
  phoneLabel: string | null;
  whatsappHref: string | null;
  whatsappLabel: string;
  phoneVariant?: "primary" | "secondary";
  whatsappVariant?: "primary" | "secondary";
  testIdPrefix?: string;
};

const PRIMARY =
  "inline-flex min-h-11 w-full items-center justify-center gap-2 rounded-lg bg-primary px-5 text-body font-semibold text-surface focus-visible:shadow-focusRing focus-visible:outline-none sm:w-auto";
const SECONDARY =
  "inline-flex min-h-11 w-full items-center justify-center gap-2 rounded-lg border border-border bg-surface px-5 text-body font-semibold text-text transition-colors hover:border-primary/40 focus-visible:shadow-focusRing focus-visible:outline-none sm:w-auto";

function buttonClass(variant: "primary" | "secondary"): string {
  return variant === "primary" ? PRIMARY : SECONDARY;
}

/** Paired call + WhatsApp actions using config-resolved hrefs (no hardcoded MSISDN). */
export function SupportChannelLinks({
  phoneHref,
  phoneLabel,
  whatsappHref,
  whatsappLabel,
  phoneVariant = "primary",
  whatsappVariant = "secondary",
  testIdPrefix = "support",
}: SupportChannelLinksProps) {
  if (!phoneHref && !whatsappHref) {
    return null;
  }

  return (
    <div className="flex flex-col gap-2 sm:flex-row sm:flex-wrap">
      {phoneHref && phoneLabel ? (
        <a
          className={buttonClass(phoneVariant)}
          data-testid={`${testIdPrefix}-phone`}
          href={phoneHref}
        >
          {phoneLabel}
        </a>
      ) : null}
      {whatsappHref ? (
        <a
          className={buttonClass(whatsappVariant)}
          data-testid={`${testIdPrefix}-whatsapp`}
          href={whatsappHref}
          rel="noopener noreferrer"
          target="_blank"
        >
          <WhatsappIcon className="h-4 w-4 shrink-0" />
          {whatsappLabel}
        </a>
      ) : null}
    </div>
  );
}
