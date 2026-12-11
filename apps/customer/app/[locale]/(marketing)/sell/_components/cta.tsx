import Link from "next/link";

import { bookAVisitPath } from "../../../../../lib/book-a-visit";

import { getVendorJoinUrl, getVendorLoginUrl } from "./vendor-app";

type PitchTranslator = {
  (key: string, values?: Record<string, string | number>): string;
};

type CtaProps = {
  locale: string;
  t: PitchTranslator;
};

const BUTTON_CLASS =
  "inline-flex h-12 min-h-12 w-full max-w-xs items-center justify-center rounded bg-primary px-6 text-body font-medium text-surface transition-colors duration-fast hover:bg-primary-deep focus-visible:outline-none focus-visible:shadow-focusRing sm:w-auto";

export function Cta({ locale, t }: CtaProps) {
  const loginUrl = getVendorLoginUrl(locale);
  const joinUrl = getVendorJoinUrl(locale);

  return (
    <section aria-labelledby="cta-heading" className="border-t border-border bg-bg px-4 py-12">
      <div className="mx-auto w-full max-w-3xl space-y-6 text-center">
        <h2 id="cta-heading" className="font-display text-h2 text-display-ink">
          {t("cta.heading")}
        </h2>
        <p className="text-body text-text-2">{t("cta.body")}</p>
        <Link className={BUTTON_CLASS} data-testid="vendor-signup-cta" href={joinUrl}>
          {t("cta.button")}
        </Link>
        <p className="text-sm text-text-2">
          <a
            className="font-medium text-primary underline-offset-2 hover:underline"
            data-testid="vendor-cta-signin-link"
            href={loginUrl}
          >
            {t("cta.haveAccountSignIn")}
          </a>
        </p>
        <p className="text-sm text-text-2">
          <Link
            className="font-medium text-primary underline-offset-2 hover:underline"
            data-testid="book-a-visit-cta"
            href={bookAVisitPath(locale)}
          >
            {t("bookVisit.label")}
          </Link>
          <span className="mt-1 block text-text-3">{t("bookVisit.hint")}</span>
        </p>
      </div>
    </section>
  );
}
