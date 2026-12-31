import { loadNamespace, LOCALES, type Locale } from "@vergeo/i18n";
import Link from "next/link";
import { setRequestLocale } from "next-intl/server";
import { Suspense } from "react";

import { vendorTabTitle } from "../../../lib/page-title";
import { isVendorCollectionsAccessible } from "../../../lib/vendor-collections-access";
import { VendorPage } from "../_components/vendor-page";
import { ListSkeleton } from "../_components/vendor-skeletons";

import { ListingsManageList } from "./_components/listings-manage-list";

import type { Metadata } from "next";

type PageProps = {
  params: Promise<{ locale: string }>;
};

export function generateStaticParams() {
  return LOCALES.map((locale) => ({ locale }));
}

export async function generateMetadata({ params }: PageProps): Promise<Metadata> {
  const { locale } = await params;
  const vendorMessages = await loadNamespace(locale as Locale, "vendor");
  const manage = vendorMessages.listings as {
    manage: { meta: { title: string; description: string } };
  };
  return {
    title: vendorTabTitle(manage.manage.meta.title),
    description: manage.manage.meta.description,
    robots: { index: false, follow: false },
  };
}

export default async function ListingsPage({ params }: PageProps) {
  const { locale } = await params;
  setRequestLocale(locale);
  const showCollections = await isVendorCollectionsAccessible();
  const vendorMessages = (await loadNamespace(
    (LOCALES.includes(locale as Locale) ? locale : "en") as Locale,
    "vendor",
  )) as { collections: { title: string }; listings: { manage: { loading: string } } };

  return (
    <VendorPage width="full">
      {showCollections ? (
        <p className="mb-3">
          <Link
            href={`/${locale}/storefront/collections`}
            className="inline-flex min-h-11 items-center text-sm font-medium text-primary no-underline"
          >
            {vendorMessages.collections.title}
          </Link>
        </p>
      ) : null}
      {/* The list reads ?wholesale=1 from the URL, which needs a boundary on a static page. */}
      <Suspense fallback={<ListSkeleton label={vendorMessages.listings.manage.loading} />}>
        <ListingsManageList locale={locale} />
      </Suspense>
    </VendorPage>
  );
}
