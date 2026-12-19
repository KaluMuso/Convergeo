import { loadNamespace, LOCALES, type Locale } from "@vergeo/i18n";
import { createTranslator, type AbstractIntlMessages } from "next-intl";
import { setRequestLocale } from "next-intl/server";
import { Suspense } from "react";

import { EventTeamAcceptFallback } from "./_components/event-team-accept-fallback";
import { EventTeamAcceptForm } from "./_components/event-team-accept-form";

import type { Metadata } from "next";

export const metadata: Metadata = {
  robots: { index: false, follow: false },
};

type PageProps = {
  params: Promise<{ locale: string }>;
};

export function generateStaticParams() {
  return LOCALES.map((locale) => ({ locale }));
}

export default async function EventTeamAcceptPage({ params }: PageProps) {
  const { locale } = await params;
  setRequestLocale(locale);
  // Request config only ships `common`; load the events namespace explicitly.
  const events = await loadNamespace(locale as Locale, "events");
  const t = createTranslator({
    locale,
    messages: { events } as AbstractIntlMessages,
    namespace: "events",
  }) as unknown as (key: string) => string;

  return (
    <main
      id="event-team-accept-main"
      className="mx-auto flex w-full max-w-xl flex-col gap-4 overflow-x-clip px-4 py-8"
    >
      <header className="space-y-1">
        <h1 className="font-display text-xl text-display-ink">{t("teamAccept.title")}</h1>
        <p className="text-sm text-text-2">{t("teamAccept.intro")}</p>
      </header>
      <Suspense fallback={<EventTeamAcceptFallback />}>
        <EventTeamAcceptForm />
      </Suspense>
    </main>
  );
}
