import Link from "next/link";

import {
  BOOK_A_VISIT_PHONE_DISPLAY,
  BOOK_A_VISIT_PHONE_TEL,
} from "../../../../../lib/book-a-visit";
import { getSupportEmail } from "../../contact/_components/config";
import { getSocialLinks } from "../../contact/_components/social-links";

type BookAVisitLabels = {
  facebook: { label: string; hint: string; external: string };
  phone: { label: string; hint: string };
  email: { label: string; hint: string };
};

type BookAVisitContactProps = {
  labels: BookAVisitLabels;
};

const ROW_CLASS =
  "flex min-h-12 flex-col justify-center gap-1 rounded-lg border border-border bg-surface px-4 py-3 transition-colors hover:border-primary/40 focus-within:shadow-focusRing";
const LINK_CLASS =
  "font-medium text-primary underline-offset-2 hover:underline focus-visible:outline-none";

export function BookAVisitContact({ labels }: BookAVisitContactProps) {
  const facebookUrl = getSocialLinks().facebook;
  const email = getSupportEmail();

  return (
    <ul className="space-y-3" data-testid="book-a-visit-methods">
      <li>
        {facebookUrl ? (
          <a
            className={ROW_CLASS}
            data-testid="book-a-visit-facebook"
            href={facebookUrl}
            rel="noopener noreferrer"
            target="_blank"
          >
            <span className={LINK_CLASS}>{labels.facebook.label}</span>
            <span className="text-sm text-text-2">{labels.facebook.hint}</span>
            <span className="sr-only">{labels.facebook.external}</span>
          </a>
        ) : (
          <div className={ROW_CLASS} data-testid="book-a-visit-facebook-missing">
            <span className="font-medium text-text">{labels.facebook.label}</span>
            <span className="text-sm text-text-2">{labels.facebook.hint}</span>
          </div>
        )}
      </li>
      <li>
        <a className={ROW_CLASS} data-testid="book-a-visit-phone" href={BOOK_A_VISIT_PHONE_TEL}>
          <span className={LINK_CLASS}>{labels.phone.label}</span>
          <span className="text-sm text-text-2">{BOOK_A_VISIT_PHONE_DISPLAY}</span>
        </a>
      </li>
      <li>
        <Link className={ROW_CLASS} data-testid="book-a-visit-email" href={`mailto:${email}`}>
          <span className={LINK_CLASS}>{labels.email.label}</span>
          <span className="text-sm text-text-2">{email}</span>
        </Link>
      </li>
    </ul>
  );
}
