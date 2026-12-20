import { LOCALES, type Locale } from "@vergeo/i18n";
import { EmptyState } from "@vergeo/ui/src/empty-state";
import { LinkButton } from "@vergeo/ui/src/link-button";
import { PageHeader } from "@vergeo/ui/src/page-header";
import Link from "next/link";
import { notFound } from "next/navigation";
import { setRequestLocale } from "next-intl/server";

import { SupplyCard } from "./_components/supply-card";
import { fetchSupplies } from "./_lib/supplies-api";
import { getSuppliesTranslator } from "./_lib/translator";

import type { Metadata } from "next";

// Identity-independent list, but the whole surface sits behind a flag: keep it fresh.
export const revalidate = 30;

type PageProps = {
  params: Promise<{ locale: string }>;
  searchParams: Promise<Record<string, string | string[] | undefined>>;
};

function parseCursor(raw: string | string[] | undefined): number {
  const value = Number(Array.isArray(raw) ? raw[0] : raw);
  return Number.isInteger(value) && value >= 0 && value <= 1_000_000 ? value : 0;
}

export async function generateMetadata({ params }: Pick<PageProps, "params">): Promise<Metadata> {
  const { locale } = await params;
  const t = await getSuppliesTranslator(locale);
  // Not indexed: supplies are a flagged B2B surface (also disallowed in robots.txt).
  return {
    title: t("metaTitle"),
    description: t("metaDescription"),
    robots: { index: false, follow: false },
  };
}

export default async function SuppliesPage({ params, searchParams }: PageProps) {
  const { locale } = await params;
  if (!LOCALES.includes(locale as Locale)) {
    notFound();
  }
  setRequestLocale(locale);
  const cursor = parseCursor((await searchParams).cursor);
  const [t, result] = await Promise.all([getSuppliesTranslator(locale), fetchSupplies(cursor)]);

  // Flag off answers 404: the page must not exist at all.
  if (result.kind === "not_found") {
    notFound();
  }
  if (result.kind === "unavailable") {
    return (
      <div className="mx-auto w-full max-w-3xl py-10">
        <EmptyState
          title={t("unavailableTitle")}
          body={t("unavailableBody")}
          data-testid="supplies-unavailable"
          action={
            <LinkButton
              href={`/${locale}/supplies`}
              variant="primary"
              className="rounded-lg text-sm"
              LinkComponent={Link}
            >
              {t("retry")}
            </LinkButton>
          }
        />
      </div>
    );
  }

  const { items, next_cursor: nextCursor } = result.data;
  const labels = {
    from: (price: string) => t("from", { price }),
    minOrder: (count: number) => t("minOrder", { count }),
    inStock: t("inStock"),
    outOfStock: t("outOfStock"),
    soldBy: (vendor: string) => t("soldBy", { vendor }),
  };

  return (
    <div className="mx-auto flex w-full max-w-6xl flex-col gap-5 py-2 md:py-4">
      <PageHeader title={t("title")} subtitle={t("intro")} />
      {items.length === 0 ? (
        <EmptyState title={t("emptyTitle")} body={t("emptyBody")} data-testid="supplies-empty" />
      ) : (
        <ul
          className="m-0 grid list-none grid-cols-2 gap-3 p-0 md:grid-cols-3 lg:grid-cols-4"
          data-testid="supplies-grid"
        >
          {items.map((item) => (
            <SupplyCard
              key={item.id}
              locale={locale}
              item={item}
              cloudName={process.env.NEXT_PUBLIC_CLOUDINARY_CLOUD_NAME}
              labels={labels}
            />
          ))}
        </ul>
      )}
      {nextCursor ? (
        <LinkButton
          href={`/${locale}/supplies?cursor=${encodeURIComponent(nextCursor)}`}
          variant="secondary"
          className="self-center rounded-pill px-6 text-sm"
          LinkComponent={Link}
        >
          {t("loadMore")}
        </LinkButton>
      ) : null}
    </div>
  );
}
