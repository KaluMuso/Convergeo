import { LOCALES, type Locale } from "@vergeo/i18n";
import { setRequestLocale } from "next-intl/server";

import { buildPageMetadata } from "../../../../lib/page-title";
import { getAccountTranslator } from "../_components/account-server";

import { RecentlyViewedPanel } from "./_components/recently-viewed-panel";

import type { Metadata } from "next";

type PageProps = {
  params: Promise<{ locale: string }>;
};

export function generateStaticParams() {
  return LOCALES.map((locale) => ({ locale }));
}

export async function generateMetadata({
  params,
}: {
  params: Promise<{ locale: string }>;
}): Promise<Metadata> {
  const { locale } = await params;
  return buildPageMetadata(locale, "account", "recent.title");
}

export default async function AccountRecentPage({ params }: PageProps) {
  const { locale } = await params;

  if (!LOCALES.includes(locale as Locale)) {
    return null;
  }

  setRequestLocale(locale);
  const t = await getAccountTranslator(locale);

  return (
    <div className="min-w-0 overflow-x-hidden" data-testid="account-recent-page">
      <RecentlyViewedPanel
        locale={locale}
        labels={{
          title: t("recent.title"),
          description: t("recent.description"),
          privacyNote: t("recent.privacyNote"),
          emptyTitle: t("recent.emptyTitle"),
          emptyBody: t("recent.emptyBody"),
          browseCta: t("recent.browseCta"),
          clear: t("recent.clear"),
          clearing: t("recent.clearing"),
          loading: t("common.loading"),
          remove: t("recent.remove"),
          removeLabel: String(t.raw("recent.removeLabel")),
          viewProduct: t("recent.viewProduct"),
        }}
      />
    </div>
  );
}
