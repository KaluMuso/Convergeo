import { loadNamespace, type Locale } from "@vergeo/i18n";
import { setRequestLocale } from "next-intl/server";

import { vendorTabTitle } from "../../../../../lib/page-title";
import { VendorPage } from "../../../_components/vendor-page";

import { ListingEditForm } from "./_components/listing-edit-form";

import type { Metadata } from "next";

/**
 * Protected, per-listing route — always rendered per request.
 *
 * This segment carries TWO dynamic params (`[locale]` and `[id]`), but the page
 * exported a `generateStaticParams()` that could never enumerate `id`, so
 * Next.js classified the route static.
 *
 * `id` is an arbitrary listing UUID: there is no enumerable set, so no
 * `generateStaticParams()` on this segment can be correct. The shared vendor
 * locale layout also resolves nav capabilities per request — `cookies()`, an
 * authenticated Supabase `auth.getUser()` and `cache: "no-store"` API probes —
 * so a static classification here is the same "Page changed from static to
 * dynamic at runtime" defect already proven live on /[locale]/orders/[id] and
 * /[locale]/events/[id]/scan in staging run 35456698878. Listing data is
 * owner-scoped and must never be prerendered or cached.
 *
 * apps/vendor/app/protected-dynamic-routes.test.ts pins this contract.
 */
export const dynamic = "force-dynamic";

type PageProps = {
  params: Promise<{ locale: string; id: string }>;
};

export async function generateMetadata({ params }: PageProps): Promise<Metadata> {
  const { locale } = await params;
  const vendorMessages = await loadNamespace(locale as Locale, "vendor");
  const manage = vendorMessages.listings as {
    manage: { edit: { meta: { title: string; description: string } } };
  };
  return {
    title: vendorTabTitle(manage.manage.edit.meta.title),
    description: manage.manage.edit.meta.description,
    robots: { index: false, follow: false },
  };
}

export default async function EditListingPage({ params }: PageProps) {
  const { locale, id } = await params;
  setRequestLocale(locale);

  return (
    <VendorPage width="form">
      <ListingEditForm locale={locale} listingId={id} />
    </VendorPage>
  );
}
