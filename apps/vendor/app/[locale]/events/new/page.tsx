import { loadNamespace, LOCALES, type Locale } from "@vergeo/i18n";
import { setRequestLocale } from "next-intl/server";

import { vendorTabTitle } from "../../../../lib/page-title";
import { VendorPage } from "../../_components/vendor-page";
import { EventForm } from "../_components/event-form";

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
  const events = vendorMessages.events as {
    form: { createTitle: string; createMeta: { description: string } };
  };
  return {
    title: vendorTabTitle(events.form.createTitle),
    description: events.form.createMeta.description,
    robots: { index: false, follow: false },
  };
}

export default async function NewEventPage({ params }: PageProps) {
  const { locale } = await params;
  setRequestLocale(locale);

  return (
    <VendorPage width="form">
      <EventForm locale={locale} mode="create" />
    </VendorPage>
  );
}
