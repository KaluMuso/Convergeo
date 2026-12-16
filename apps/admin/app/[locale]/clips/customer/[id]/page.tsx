import { LOCALES } from "@vergeo/i18n";
import { setRequestLocale } from "next-intl/server";

import { adminSectionPageMetadata } from "../../../../../lib/admin-page-metadata";
import { CustomerClipDecisionPanel } from "../../_components/CustomerClipDecisionPanel";

import type { Metadata } from "next";

type PageProps = {
  params: Promise<{ locale: string; id: string }>;
};

export async function generateMetadata({ params }: PageProps): Promise<Metadata> {
  const { locale } = await params;
  return adminSectionPageMetadata(locale, "admin.clips.customer.detail", "title");
}

export function generateStaticParams() {
  return LOCALES.map((locale) => ({ locale }));
}

export default async function CustomerClipReviewDetailPage({ params }: PageProps) {
  const { locale, id } = await params;
  setRequestLocale(locale);

  return <CustomerClipDecisionPanel clipId={id} locale={locale} />;
}
