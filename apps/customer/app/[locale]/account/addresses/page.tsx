import { LOCALES, type Locale } from "@vergeo/i18n";
import { setRequestLocale } from "next-intl/server";

import { buildPageMetadata } from "../../../../lib/page-title";
import { createAccountApiClient } from "../_components/account-api";
import { getAccountAccessToken, getAccountTranslator } from "../_components/account-server";
import { AddressManager } from "../_components/address-manager";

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
  return buildPageMetadata(locale, "account", "addresses.title");
}

export default async function AccountAddressesPage({ params }: PageProps) {
  const { locale } = await params;

  if (!LOCALES.includes(locale as Locale)) {
    return null;
  }

  setRequestLocale(locale);
  const accessToken = await getAccountAccessToken(locale);
  const t = await getAccountTranslator(locale);
  const api = createAccountApiClient(() => accessToken);
  const addresses = await api.listAddresses();

  const formLabels = {
    label: t("addresses.label"),
    labelPlaceholder: t("addresses.labelPlaceholder"),
    landmark: t("addresses.landmark"),
    landmarkPlaceholder: t("addresses.landmarkPlaceholder"),
    landmarkHelp: t("addresses.landmarkHelp"),
    phone: t("addresses.phone"),
    phonePlaceholder: t("addresses.phonePlaceholder"),
    latitude: t("addresses.latitude"),
    longitude: t("addresses.longitude"),
    coordsHelp: t("addresses.coordsHelp"),
    useGps: t("addresses.useGps"),
    gpsLoading: t("addresses.gpsLoading"),
    gpsDenied: t("addresses.gpsDenied"),
    gpsUnavailable: t("addresses.gpsUnavailable"),
    mapPreview: t("addresses.mapPreview"),
    mapAlt: String(t.raw("addresses.mapAlt")),
    mapEmpty: t("addresses.mapEmpty"),
    coordsTemplate: String(t.raw("addresses.coordsTemplate")),
    save: t("addresses.save"),
    saving: t("addresses.saving"),
    cancel: t("addresses.cancel"),
    requiredLandmark: t("addresses.requiredLandmark"),
    error: t("addresses.error"),
    required: t("common.required"),
  };

  return (
    <section aria-labelledby="account-addresses-heading" className="space-y-4 sm:space-y-6">
      <header className="max-w-2xl space-y-1">
        <h2 id="account-addresses-heading" className="font-display text-h2 text-display-ink">
          {t("addresses.title")}
        </h2>
        <p className="text-sm text-text-2">{t("addresses.description")}</p>
      </header>
      <AddressManager
        locale={locale}
        accessToken={accessToken}
        initialAddresses={addresses}
        labels={{
          ...formLabels,
          add: t("addresses.add"),
          edit: t("addresses.edit"),
          emptyTitle: t("addresses.emptyTitle"),
          emptyBody: t("addresses.emptyBody"),
          countLabel: t("addresses.count", { count: addresses.length }),
          coordsTemplate: String(t.raw("addresses.coordsTemplate")),
          delete: t("addresses.delete"),
          deleteConfirmTitle: t("addresses.deleteConfirmTitle"),
          deleteConfirmBody: t("addresses.deleteConfirmBody"),
          deleteBlocked: t("addresses.deleteBlocked"),
          deleteFailed: t("addresses.deleteFailed"),
          saved: t("addresses.saved"),
        }}
      />
    </section>
  );
}
