import { createServerClient } from "@vergeo/auth/server-client";
import { loadNamespace, LOCALES, type Locale } from "@vergeo/i18n";
import { cookies } from "next/headers";
import { setRequestLocale } from "next-intl/server";

import { PAYOUT_ZAMTEL_ENABLED_FLAG, readFeatureFlag } from "../../../../lib/feature-flags";
import { vendorTabTitle } from "../../../../lib/page-title";
import { VendorPage } from "../../_components/vendor-page";
import { PayoutMethodForm } from "../_components/payout-method-form";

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
  const payouts = vendorMessages.payouts as {
    method: { meta: { title: string; description: string } };
  };
  return {
    title: vendorTabTitle(payouts.method.meta.title),
    description: payouts.method.meta.description,
    robots: { index: false, follow: false },
  };
}

export default async function PayoutMethodPage({ params }: PageProps) {
  const { locale } = await params;
  setRequestLocale(locale);
  const supabase = createServerClient(await cookies());
  const payoutZamtelEnabled = await readFeatureFlag(supabase, PAYOUT_ZAMTEL_ENABLED_FLAG);

  return (
    <VendorPage width="form">
      <PayoutMethodForm locale={locale} payoutZamtelEnabled={payoutZamtelEnabled} />
    </VendorPage>
  );
}
