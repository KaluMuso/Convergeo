import { loadNamespace, LOCALES, type Locale } from "@vergeo/i18n";
import { EmptyState } from "@vergeo/ui/src/empty-state";
import { glassClass } from "@vergeo/ui/src/glass";
import { PageHeader } from "@vergeo/ui/src/page-header";
import { buildCanonicalAlternates } from "@vergeo/ui/src/seo/json-ld";
import Link from "next/link";
import { notFound } from "next/navigation";
import { createTranslator, type AbstractIntlMessages } from "next-intl";
import { getMessages, setRequestLocale } from "next-intl/server";

import { fetchStorefrontConfig } from "../../../../lib/storefront-config";
import { resolveBusinessGate, suppliesRouteAllowed } from "../../../../lib/supplies/business-gate";
import { fetchSuppliesRows } from "../../../../lib/supplies/fetch-supplies";
import { SuppliesChrome } from "../_components/supplies/supplies-chrome";

import type { Metadata } from "next";

export const revalidate = 0;

type PageProps = {
  params: Promise<{ locale: string }>;
};

type SuppliesTranslator = (key: string, values?: Record<string, string | number>) => string;

async function getTranslator(locale: string): Promise<SuppliesTranslator> {
  const baseMessages = await getMessages();
  const suppliesMessages = await loadNamespace(locale as Locale, "supplies");
  const messages = { ...baseMessages, supplies: suppliesMessages } as AbstractIntlMessages;
  return createTranslator({
    locale,
    messages,
    namespace: "supplies",
  }) as unknown as SuppliesTranslator;
}

export async function generateMetadata({ params }: PageProps): Promise<Metadata> {
  const { locale } = await params;
  const gate = await resolveBusinessGate();
  if (!gate.eligible) {
    return { title: "Not found", robots: { index: false, follow: false } };
  }
  const t = await getTranslator(locale);
  return {
    title: t("page.title"),
    description: t("page.subtitle"),
    alternates: buildCanonicalAlternates(locale, "supplies"),
    robots: { index: false, follow: false },
  };
}

export default async function SuppliesPage({ params }: PageProps) {
  const { locale } = await params;
  if (!LOCALES.includes(locale as Locale)) {
    return null;
  }

  setRequestLocale(locale);
  const gate = await resolveBusinessGate();
  // D36: 404 before any supplies chrome renders for guests and consumers.
  if (!suppliesRouteAllowed(gate)) {
    notFound();
  }

  const [t, rows, storefront] = await Promise.all([
    getTranslator(locale),
    fetchSuppliesRows(gate.accessToken),
    fetchStorefrontConfig(),
  ]);

  return (
    <SuppliesChrome verticalShellV2={storefront.verticalShellV2}>
      <PageHeader title={t("page.title")} subtitle={t("page.subtitle")} />
      <p className="m-0 text-sm text-text-2">{t("page.moqRule")}</p>
      {rows.length === 0 ? (
        <EmptyState title={t("page.emptyTitle")} body={t("page.emptyBody")} />
      ) : (
        <ul className="m-0 grid list-none gap-3 p-0">
          {rows.map((row) => (
            <li key={row.id}>
              <Link
                href={`/${locale}/supplies/${encodeURIComponent(row.id)}`}
                className={`card-lift block rounded-xl p-4 no-underline ${glassClass("card")}`}
                data-testid="supplies-listing-link"
              >
                <p className="m-0 font-semibold text-text">{row.title}</p>
                <p className="m-0 mt-1 text-sm text-text-2">
                  {t("listing.moq", { moq: row.moq })}
                  {storefront.suppliesCalculator ? ` · ${t("listing.openCalculator")}` : null}
                </p>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </SuppliesChrome>
  );
}
