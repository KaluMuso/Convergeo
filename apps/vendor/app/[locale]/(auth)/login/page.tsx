import { loadNamespace, LOCALES, type Locale } from "@vergeo/i18n";
import { createTranslator, type AbstractIntlMessages } from "next-intl";
import { getMessages, setRequestLocale } from "next-intl/server";

import { createLoginLabels } from "../../../../../customer/app/[locale]/(auth)/_components/auth-labels";
import { AuthLoginShell } from "../../../../../customer/app/[locale]/(auth)/_components/login-shell";
import { VendorAuthChrome } from "../_components/vendor-auth-chrome";

type PageProps = {
  params: Promise<{ locale: string }>;
  searchParams: Promise<{ next?: string }>;
};

export function generateStaticParams() {
  return LOCALES.map((locale) => ({ locale }));
}

export default async function VendorLoginPage({ params, searchParams }: PageProps) {
  const { locale } = await params;
  const { next } = await searchParams;

  if (!LOCALES.includes(locale as Locale)) {
    return null;
  }

  setRequestLocale(locale);
  const baseMessages = await getMessages();
  const authMessages = await loadNamespace(locale as Locale, "auth");
  const commonMessages = await loadNamespace(locale as Locale, "common");
  const messages = {
    ...baseMessages,
    auth: authMessages,
    common: commonMessages,
  } as AbstractIntlMessages;

  const tCommon = createTranslator({ locale, messages, namespace: "common" });
  const labels = createLoginLabels(locale, messages, { variant: "vendor" });
  const phoneOtpEnabled = process.env.NEXT_PUBLIC_PHONE_OTP_ENABLED === "true";

  return (
    <VendorAuthChrome appName={tCommon("app.name")}>
      <AuthLoginShell
        locale={locale}
        variant="vendor"
        labels={labels}
        defaultNextPath={`/${locale}`}
        nextParam={next}
        showSignupLink
        phoneEnabled
        phoneOtpEnabled={phoneOtpEnabled}
      />
    </VendorAuthChrome>
  );
}
