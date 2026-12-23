import { LOCALES, type Locale } from "@vergeo/i18n";
import { setRequestLocale } from "next-intl/server";

import { buildPageMetadata } from "../../../../lib/page-title";
import { createAccountApiClient, withResolvedWhatsappPrefs } from "../_components/account-api";
import {
  getAccountAccessToken,
  getAccountTranslator,
  getLocaleSwitcherLabels,
} from "../_components/account-server";
import { PreferencesForm } from "../_components/preferences-form";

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
  return buildPageMetadata(locale, "account", "preferences.title");
}

export default async function AccountPreferencesPage({ params }: PageProps) {
  const { locale } = await params;

  if (!LOCALES.includes(locale as Locale)) {
    return null;
  }

  setRequestLocale(locale);
  const accessToken = await getAccountAccessToken(locale);
  const t = await getAccountTranslator(locale);
  const localeSwitcherLabels = await getLocaleSwitcherLabels(locale);
  const api = createAccountApiClient(() => accessToken);
  const preferences = await api.getPreferences();

  return (
    <section
      className="min-w-0 space-y-4 overflow-x-hidden sm:space-y-6"
      data-testid="preferences-page"
    >
      <header className="max-w-2xl space-y-1">
        <h2 className="font-display text-h2 text-display-ink">{t("preferences.title")}</h2>
        <p className="text-sm text-text-2">{t("preferences.description")}</p>
      </header>
      <div className="max-w-2xl">
        <PreferencesForm
          accessToken={accessToken}
          locale={locale}
          initialPrefs={withResolvedWhatsappPrefs(preferences)}
          localeSwitcherLabels={localeSwitcherLabels}
          labels={{
            themeTitle: t("preferences.themeTitle"),
            themeDescription: t("preferences.themeDescription"),
            themeLight: t("preferences.themeLight"),
            themeDark: t("preferences.themeDark"),
            themeSystem: t("preferences.themeSystem"),
            notificationsTitle: t("preferences.notificationsTitle"),
            whatsapp: t("preferences.whatsapp"),
            whatsappHelp: t("preferences.whatsappHelp"),
            email: t("preferences.email"),
            emailHelp: t("preferences.emailHelp"),
            offers: t("preferences.offers"),
            offersHelp: t("preferences.offersHelp"),
            save: t("preferences.save"),
            saving: t("preferences.saving"),
            saved: t("preferences.saved"),
            error: t("preferences.error"),
          }}
        />
      </div>
    </section>
  );
}
