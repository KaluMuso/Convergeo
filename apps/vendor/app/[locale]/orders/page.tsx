import { loadNamespace, LOCALES, type Locale } from "@vergeo/i18n";
import { setRequestLocale } from "next-intl/server";

import { vendorTabTitle } from "../../../lib/page-title";
import { VendorPage } from "../_components/vendor-page";

import { OrdersQueueView } from "./_components/orders-queue-view";

import type { Metadata } from "next";

type PageProps = {
  params: Promise<{ locale: string }>;
  searchParams: Promise<{ status?: string }>;
};

export function generateStaticParams() {
  return LOCALES.map((locale) => ({ locale }));
}

export async function generateMetadata({ params }: PageProps): Promise<Metadata> {
  const { locale } = await params;
  const vendorMessages = await loadNamespace(locale as Locale, "vendor");
  const queue = vendorMessages.queue as { meta: { title: string; description: string } };
  return {
    title: vendorTabTitle(queue.meta.title),
    description: queue.meta.description,
    robots: { index: false, follow: false },
  };
}

export default async function VendorOrdersQueuePage({ params, searchParams }: PageProps) {
  const { locale } = await params;
  const { status } = await searchParams;
  setRequestLocale(locale);

  return (
    <VendorPage width="full">
      <OrdersQueueView locale={locale} initialStatus={status ?? "needs_action"} />
    </VendorPage>
  );
}
