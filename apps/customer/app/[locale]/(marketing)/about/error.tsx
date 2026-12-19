"use client";

import { LinkButton } from "@vergeo/ui/src/link-button";
import Link from "next/link";
import { useLocale, useTranslations } from "next-intl";

export default function AboutError({ reset }: { reset: () => void }) {
  const locale = useLocale();
  const t = useTranslations("marketing.error");

  return (
    <main
      id="marketing-main"
      role="alert"
      data-testid="about-error"
      className="mx-auto flex w-full max-w-2xl flex-col gap-4 px-4 py-8"
    >
      <h1 className="font-display text-h1 text-display-ink">{t("heading")}</h1>
      <p className="text-body text-text-2">{t("body")}</p>
      <div className="flex w-full flex-col gap-3 sm:flex-row">
        <button
          type="button"
          className="inline-flex min-h-11 items-center justify-center rounded bg-primary px-5 text-body font-semibold text-[var(--primary-btn-fg)] focus-visible:outline-none focus-visible:shadow-focusRing"
          onClick={reset}
        >
          {t("retry")}
        </button>
        <LinkButton href={`/${locale}/help`} variant="secondary" LinkComponent={Link}>
          {t("help")}
        </LinkButton>
        <LinkButton href={`/${locale}`} variant="secondary" LinkComponent={Link}>
          {t("home")}
        </LinkButton>
      </div>
    </main>
  );
}
