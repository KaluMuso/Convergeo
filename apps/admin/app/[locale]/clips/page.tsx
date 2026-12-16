import { LOCALES } from "@vergeo/i18n";
import Link from "next/link";
import { setRequestLocale } from "next-intl/server";

import { adminNavPageMetadata } from "../../../lib/admin-page-metadata";
import { getAdminTranslator } from "../../../lib/admin-translator";
import { clipsCustomerEnabled } from "../../../lib/clips-customer-flag";

import { ClipQueue } from "./_components/ClipQueue";
import { ClipsAudienceNav } from "./_components/ClipsAudienceNav";

import type { Metadata } from "next";

type PageProps = {
  params: Promise<{ locale: string }>;
};

export async function generateMetadata({ params }: PageProps): Promise<Metadata> {
  const { locale } = await params;
  return adminNavPageMetadata(locale, "clips");
}

export function generateStaticParams() {
  return LOCALES.map((locale) => ({ locale }));
}

export default async function ClipReviewQueuePage({ params }: PageProps) {
  const { locale } = await params;
  setRequestLocale(locale);
  const t = await getAdminTranslator(locale, "admin.clips");
  const customerEnabled = await clipsCustomerEnabled();

  return (
    <div className="space-y-4">
      <ClipsAudienceNav locale={locale} audience="vendor" customerEnabled={customerEnabled} />
      <header className="space-y-1">
        <h1 className="font-serif text-xl text-text">{t("title")}</h1>
        <p className="text-sm text-muted">{t("intro")}</p>
        <Link
          href={`/${locale}/clips/pilot`}
          className="tap inline-flex min-h-11 items-center text-sm text-primary underline"
          data-testid="admin-clips-pilot-link"
        >
          {t("pilotLink")}
        </Link>
      </header>
      <ClipQueue locale={locale} />
    </div>
  );
}
