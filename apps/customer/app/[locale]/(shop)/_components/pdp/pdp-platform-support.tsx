import { SupportChannelLinks } from "../../../(marketing)/contact/_components/support-channel-links";

export type PdpPlatformSupportProps = {
  heading: string;
  body: string;
  phoneHref: string | null;
  phoneLabel: string | null;
  whatsappHref: string | null;
  whatsappLabel: string;
};

/** Convergeo (not vendor) support — call / WhatsApp during pilot. */
export function PdpPlatformSupport({
  heading,
  body,
  phoneHref,
  phoneLabel,
  whatsappHref,
  whatsappLabel,
}: PdpPlatformSupportProps) {
  if (!phoneHref && !whatsappHref) {
    return null;
  }

  return (
    <section
      className="mt-4 space-y-2 rounded-lg border border-border bg-bg-2 p-4"
      data-testid="pdp-platform-support"
    >
      <h3 className="font-display text-h3 text-display-ink">{heading}</h3>
      <p className="text-sm text-text-2">{body}</p>
      <SupportChannelLinks
        phoneHref={phoneHref}
        phoneLabel={phoneLabel}
        whatsappHref={whatsappHref}
        whatsappLabel={whatsappLabel}
        phoneVariant="secondary"
        whatsappVariant="secondary"
        testIdPrefix="pdp-platform-support"
      />
    </section>
  );
}
