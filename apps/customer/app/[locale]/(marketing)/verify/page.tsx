import { loadNamespace, LOCALES, type Locale } from "@vergeo/i18n";
import { glassClass } from "@vergeo/ui/src/glass";
import { notFound } from "next/navigation";
import { createTranslator, type AbstractIntlMessages } from "next-intl";
import { getMessages, setRequestLocale } from "next-intl/server";

import { customerSeoDocumentTitle } from "../../../../lib/page-title";

import { VendorVerifyLookupForm } from "./_components/vendor-verify-lookup-form";
import { VendorVerifyResultCard } from "./_components/vendor-verify-result-card";
import { lookupVendorTrust } from "./_lib/lookup-vendor-trust";
import { normalizeShopSlug } from "./_lib/public-vendor-trust";

import type { Metadata } from "next";

type MarketingTranslator = (key: string, values?: Record<string, string | number>) => string;

async function getVerifyTranslator(locale: string): Promise<MarketingTranslator> {
  const baseMessages = await getMessages();
  const marketingMessages = await loadNamespace(locale as Locale, "marketing");
  const messages = {
    ...baseMessages,
    marketing: marketingMessages,
  } as AbstractIntlMessages;
  return createTranslator({
    locale,
    messages,
    namespace: "marketing.verify",
  }) as unknown as MarketingTranslator;
}

type PageProps = {
  params: Promise<{ locale: string }>;
  searchParams: Promise<{ slug?: string | string[] }>;
};

export function generateStaticParams() {
  return LOCALES.map((locale) => ({ locale }));
}

export async function generateMetadata({ params }: PageProps): Promise<Metadata> {
  if (process.env.NEXT_PUBLIC_VENDOR_VERIFY_ENABLED !== "true") return {};
  const { locale } = await params;
  const t = await getVerifyTranslator(locale);
  return {
    title: customerSeoDocumentTitle(t("meta.title")),
    description: t("meta.description"),
    alternates: {
      canonical: `/${locale}/verify`,
      languages: Object.fromEntries(LOCALES.map((loc) => [loc, `/${loc}/verify`])),
    },
    robots: { index: true, follow: true },
  };
}

export default async function VerifyVendorPage({ params, searchParams }: PageProps) {
  // New public page: off unless switched on for this deployment.
  if (process.env.NEXT_PUBLIC_VENDOR_VERIFY_ENABLED !== "true") notFound();
  const { locale } = await params;
  setRequestLocale(locale);
  const t = await getVerifyTranslator(locale);

  const rawSlug = (await searchParams).slug;
  const slugParam = Array.isArray(rawSlug) ? rawSlug[0] : rawSlug;
  const normalizedSlug = normalizeShopSlug(slugParam);

  let lookup: Awaited<ReturnType<typeof lookupVendorTrust>> | { kind: "invalid_slug" } | null =
    null;

  if (slugParam !== undefined && slugParam !== "") {
    if (!normalizedSlug) {
      lookup = { kind: "invalid_slug" };
    } else {
      lookup = await lookupVendorTrust(normalizedSlug);
    }
  }

  const badgeLabels = {
    verified: t("status.verified"),
    unverified: t("status.unverified"),
    verifiedDescription: t("status.verifiedDescription"),
    unverifiedDescription: t("status.unverifiedDescription"),
  };

  return (
    <main id="marketing-main" className="mx-auto w-full max-w-6xl px-4 py-6 sm:px-6 lg:px-8">
      <header className={`${glassClass("bar")} motion-safe mb-6 rounded-xl px-4 py-6 sm:px-6`}>
        <div className="mx-auto max-w-3xl space-y-3">
          <p className="text-sm font-semibold uppercase tracking-wide text-primary">
            {t("hero.eyebrow")}
          </p>
          <h1 className="font-display text-h1 text-display-ink">{t("hero.headline")}</h1>
          <p className="text-body leading-relaxed text-text-2">{t("hero.subhead")}</p>
        </div>
      </header>

      <div className="mx-auto grid max-w-3xl gap-6">
        <section
          aria-labelledby="verify-lookup-heading"
          className="rounded-xl border border-border bg-surface p-4 shadow-sm sm:p-6"
        >
          <h2 id="verify-lookup-heading" className="sr-only">
            {t("form.slugLabel")}
          </h2>
          <VendorVerifyLookupForm
            locale={locale}
            initialSlug={normalizedSlug ?? (typeof slugParam === "string" ? slugParam : "")}
            labels={{
              slugLabel: t("form.slugLabel"),
              slugPlaceholder: t("form.slugPlaceholder"),
              slugHint: t("form.slugHint"),
              submit: t("form.submit"),
              requiredMarker: t("form.requiredMarker"),
            }}
          />
          <p className="mt-4 text-sm text-text-2">{t("privacy")}</p>
        </section>

        {lookup === null ? (
          <section
            aria-labelledby="verify-empty-heading"
            className="rounded-xl border border-dashed border-border bg-surface-2/60 px-4 py-8 text-center sm:px-6"
            data-testid="vendor-verify-empty"
          >
            <h2 id="verify-empty-heading" className="font-semibold text-text">
              {t("empty.title")}
            </h2>
            <p className="mt-2 text-sm text-text-2">{t("empty.body")}</p>
          </section>
        ) : null}

        {lookup && lookup.kind === "invalid_slug" ? (
          <div
            role="alert"
            data-testid="vendor-verify-error"
            className="rounded-lg border border-danger/40 bg-danger/10 px-4 py-3 text-sm text-text"
          >
            {t("errors.invalidSlug")}
          </div>
        ) : null}

        {lookup && lookup.kind === "not_found" ? (
          <div
            role="alert"
            data-testid="vendor-verify-error"
            className="rounded-lg border border-danger/40 bg-danger/10 px-4 py-3 text-sm text-text"
          >
            {t("errors.notFound")}
          </div>
        ) : null}

        {lookup && lookup.kind === "unavailable" ? (
          <div
            role="alert"
            data-testid="vendor-verify-error"
            className="rounded-lg border border-danger/40 bg-danger/10 px-4 py-3 text-sm text-text"
          >
            {t("errors.unavailable")}
          </div>
        ) : null}

        {lookup && lookup.kind === "ok" ? (
          <VendorVerifyResultCard
            locale={locale}
            vendor={lookup.vendor}
            labels={{
              ...badgeLabels,
              shopName: t("fields.shopName"),
              joined: t("fields.joined"),
              kycLevel: t("fields.kycLevel"),
              kycLevels: {
                none: t("kycLevel.none"),
                tier1: t("kycLevel.tier1"),
                tier2: t("kycLevel.tier2"),
                tier3: t("kycLevel.tier3"),
              },
              viewShop: t("viewShop"),
            }}
          />
        ) : null}
      </div>
    </main>
  );
}
