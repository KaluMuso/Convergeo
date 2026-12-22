import { LOCALES, type Locale } from "@vergeo/i18n";
import { setRequestLocale } from "next-intl/server";

import { buildPageMetadata } from "../../../../lib/page-title";
import { profilePhoneEditEnabled } from "../../../../lib/profile-phone-gate";
import { fetchStorefrontConfig } from "../../../../lib/storefront-config";
import { createAccountApiClient, type Birthday } from "../_components/account-api";
import { getAccountAccessToken, getAccountTranslator } from "../_components/account-server";
import { BirthdayForm, type BirthdayLabels } from "../_components/birthday-form";
import { ProfileForm } from "../_components/profile-form";
import { ProfilePhone, type ProfilePhoneLabels } from "../_components/profile-phone";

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
  return buildPageMetadata(locale, "account", "profile.title");
}

export default async function AccountProfilePage({ params }: PageProps) {
  const { locale } = await params;

  if (!LOCALES.includes(locale as Locale)) {
    return null;
  }

  setRequestLocale(locale);
  const accessToken = await getAccountAccessToken(locale);
  const t = await getAccountTranslator(locale);
  const api = createAccountApiClient(() => accessToken);
  const profile = await api.getProfile();
  // Optional birthday treat (flag `birthday_greetings`). A stored birthday stays
  // visible even with the flag off so the customer can always remove it.
  const config = await fetchStorefrontConfig();
  let birthday: Birthday | null = null;
  try {
    birthday = await api.getBirthday();
  } catch {
    birthday = null;
  }
  const showBirthday = config.birthdays || Boolean(birthday?.consented);

  return (
    <section
      className="min-w-0 space-y-4 overflow-x-hidden sm:space-y-6"
      data-testid="profile-page"
    >
      <header className="max-w-2xl space-y-1">
        <h2 className="font-display text-h2 text-display-ink">{t("profile.title")}</h2>
        <p className="text-sm text-text-2">{t("profile.description")}</p>
      </header>
      <div className="max-w-2xl space-y-4 sm:space-y-6">
        <ProfileForm
          locale={locale}
          accessToken={accessToken}
          initialProfile={profile}
          labels={{
            nameLabel: t("profile.nameLabel"),
            namePlaceholder: t("profile.namePlaceholder"),
            localeLabel: t("profile.localeLabel"),
            save: t("profile.save"),
            saving: t("profile.saving"),
            updated: String(t.raw("profile.updated")),
            error: t("profile.error"),
            locales: {
              en: t("locales.en"),
              bem: t("locales.bem"),
              nya: t("locales.nya"),
              fr: t("locales.fr"),
            },
          }}
        />
        {profilePhoneEditEnabled() ? (
          <ProfilePhone
            accessToken={accessToken}
            currentPhone={profile.phone}
            labels={{
              ...(t.raw("profile.phoneFlow") as Omit<
                ProfilePhoneLabels,
                "phoneLabel" | "phoneHelp"
              >),
              phoneLabel: t("profile.phoneLabel"),
              phoneHelp: t("profile.phoneHelp"),
            }}
          />
        ) : (
          <div className="space-y-1" data-testid="profile-phone-coming-soon">
            <p className="text-sm font-medium text-display-ink">{t("profile.phoneLabel")}</p>
            <p className="text-sm text-text-2">{profile.phone ?? t("profile.phoneNone")}</p>
            <p className="text-xs text-text-2">{t("profile.phoneComingSoon")}</p>
          </div>
        )}
        {showBirthday ? (
          <BirthdayForm
            accessToken={accessToken}
            initial={birthday}
            labels={t.raw("birthday") as BirthdayLabels}
          />
        ) : null}
      </div>
    </section>
  );
}
