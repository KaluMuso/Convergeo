import Link from "next/link";

import {
  BOOK_A_VISIT_PHONE_DISPLAY,
  BOOK_A_VISIT_PHONE_TEL,
} from "../../../../../lib/book-a-visit";
import { buildWhatsappLink, getSupportEmail } from "../../contact/_components/config";
import { SupportChannelLinks } from "../../contact/_components/support-channel-links";

type BookAVisitLabels = {
  cta: string;
  whatsappCta: string;
  email: { label: string; hint: string };
};

type BookAVisitContactProps = {
  labels: BookAVisitLabels;
};

const SECONDARY_CLASS =
  "flex min-h-12 flex-col justify-center gap-1 rounded-lg border border-border bg-surface px-4 py-3 transition-colors hover:border-primary/40 focus-within:shadow-focusRing";

export function BookAVisitContact({ labels }: BookAVisitContactProps) {
  const email = getSupportEmail();
  const whatsappHref = buildWhatsappLink();

  return (
    <div className="space-y-3" data-testid="book-a-visit-methods">
      <SupportChannelLinks
        phoneHref={BOOK_A_VISIT_PHONE_TEL}
        phoneLabel={`${labels.cta} · ${BOOK_A_VISIT_PHONE_DISPLAY}`}
        whatsappHref={whatsappHref}
        whatsappLabel={labels.whatsappCta}
        phoneVariant="primary"
        whatsappVariant="secondary"
        testIdPrefix="book-a-visit"
      />
      <Link className={SECONDARY_CLASS} data-testid="book-a-visit-email" href={`mailto:${email}`}>
        <span className="font-medium text-primary underline-offset-2 hover:underline">
          {labels.email.label}
        </span>
        <span className="text-sm text-text-2">{email}</span>
      </Link>
    </div>
  );
}
