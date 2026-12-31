import { loadNamespace, LOCALES, type Locale } from "@vergeo/i18n";
import { notFound } from "next/navigation";
import { setRequestLocale } from "next-intl/server";

import { vendorTabTitle } from "../../../lib/page-title";
import { isShopStickerRouteAccessible } from "../../../lib/route-capabilities";
import { VendorPage } from "../_components/vendor-page";

import { StickerView } from "./_components/sticker-view";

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
  const sticker = vendorMessages.sticker as {
    meta: { title: string; description: string };
  };
  return {
    title: vendorTabTitle(sticker.meta.title),
    description: sticker.meta.description,
    robots: { index: false, follow: false },
  };
}

export default async function StickerPage({ params }: PageProps) {
  const { locale } = await params;
  setRequestLocale(locale);

  // Flag `shop_sticker_qr` (default OFF, fail closed): the route does not exist until King flips it.
  if (!(await isShopStickerRouteAccessible())) {
    notFound();
  }

  return (
    <VendorPage width="form">
      <StickerView />
    </VendorPage>
  );
}
