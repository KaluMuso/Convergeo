import { LOCALES, type Locale } from "@vergeo/i18n";
import { setRequestLocale } from "next-intl/server";

import { getAccountTranslator } from "../_components/account-server";

import { ReturnsRedirectPanel } from "./_components/returns-redirect-panel";

type PageProps = {
  params: Promise<{ locale: string }>;
};

/** Returns start from a paid order — route bookmarks land here, then continue to Orders. */
export default async function AccountReturnsPage({ params }: PageProps) {
  const { locale } = await params;
  if (!LOCALES.includes(locale as Locale)) {
    return null;
  }
  setRequestLocale(locale);
  const t = await getAccountTranslator(locale);

  return (
    <ReturnsRedirectPanel
      locale={locale}
      labels={{
        title: t("hub.returnsTitle"),
        body: t("hub.returnsBody"),
        cta: t("hub.returnsCta"),
        redirecting: t("hub.returnsRedirecting"),
      }}
    />
  );
}
