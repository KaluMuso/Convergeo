import { LOCALES, type Locale } from "@vergeo/i18n";
import { setRequestLocale } from "next-intl/server";

import { buildPageMetadata } from "../../../../lib/page-title";
import { AccountListBoundary } from "../_components/account-list-boundary";
import { getAccountListSession } from "../_components/account-list-server";

import { CustomerEnquiryInbox } from "./_components/customer-enquiry-inbox";

import type { Metadata } from "next";

type PageProps = {
  params: Promise<{ locale: string }>;
};

export async function generateMetadata({ params }: PageProps): Promise<Metadata> {
  const { locale } = await params;
  return buildPageMetadata(locale, "account", "enquiries.title", {
    index: false,
    follow: false,
  });
}

export function generateStaticParams() {
  return LOCALES.map((locale) => ({ locale }));
}

export default async function AccountEnquiriesPage({ params }: PageProps) {
  const { locale } = await params;

  if (!LOCALES.includes(locale as Locale)) {
    return null;
  }

  setRequestLocale(locale);
  const { accountId, accessToken } = await getAccountListSession(locale);

  return (
    <AccountListBoundary accountId={accountId}>
      <CustomerEnquiryInbox accessToken={accessToken} />
    </AccountListBoundary>
  );
}
