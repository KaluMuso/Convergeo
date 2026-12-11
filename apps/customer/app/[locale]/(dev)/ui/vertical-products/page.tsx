import { loadNamespace, type Locale } from "@vergeo/i18n";
import { notFound } from "next/navigation";

import {
  VerticalProductsDemo,
  type VerticalProductsDemoLabels,
} from "./_components/vertical-products-demo";

type PageProps = {
  params: Promise<{ locale: string }>;
  searchParams: Promise<{ chrome?: string }>;
};

function verticalShellDemoEnabled(): boolean {
  return process.env.NEXT_PUBLIC_ENABLE_VERTICAL_SHELL_DEMO === "true";
}

function readString(record: Record<string, unknown> | undefined, key: string): string {
  const value = record?.[key];
  return typeof value === "string" ? value : "";
}

export default async function VerticalProductsPreviewPage({ params, searchParams }: PageProps) {
  if (!verticalShellDemoEnabled()) {
    notFound();
  }

  const { locale } = await params;
  const { chrome } = await searchParams;
  const messages = await loadNamespace(locale as Locale, "verticals");
  const chromeMessages = messages.chrome as Record<string, unknown> | undefined;
  const products = (messages.v2 as { products?: Record<string, unknown> } | undefined)?.products;
  const primary = messages.primaryAction as Record<string, string> | undefined;

  const labels: VerticalProductsDemoLabels = {
    back: readString(chromeMessages, "back"),
    trustStrip: readString(chromeMessages, "trustStrip"),
    vendorMarkAria: readString(chromeMessages, "vendorMarkAria"),
    demoEyebrow: readString(products, "demoEyebrow"),
    demoLead: readString(products, "demoLead"),
    sampleName: readString(products, "sampleName"),
    sampleVendor: readString(products, "sampleVendor"),
    sampleDetail: readString(products, "sampleDetail"),
    priceAria: readString(products, "priceAria"),
    payWith: readString(products, "payWith"),
    actionLabel: primary?.addToCart ?? "",
  };

  return (
    <VerticalProductsDemo locale={locale} chrome={chrome === "v1" ? "v1" : "v2"} labels={labels} />
  );
}
