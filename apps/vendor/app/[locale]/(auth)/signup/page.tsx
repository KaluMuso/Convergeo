import { loadNamespace, LOCALES, type Locale } from "@vergeo/i18n";
import { createTranslator, type AbstractIntlMessages } from "next-intl";
import { getMessages, setRequestLocale } from "next-intl/server";

import { AuthSignupShell } from "../../../../../customer/app/[locale]/(auth)/_components/login-shell";
import { VendorAuthChrome } from "../_components/vendor-auth-chrome";

type PageProps = {
  params: Promise<{ locale: string }>;
  searchParams: Promise<{ next?: string }>;
};

export function generateStaticParams() {
  return LOCALES.map((locale) => ({ locale }));
}

/**
 * Self-serve seller sign-up (Start selling → sign-up → KYC). Creates a plain
 * account only; the vendor role is granted by admin approval after KYC, and
 * the middleware sends new accounts to /onboarding until then.
 */
export default async function VendorSignupPage({ params, searchParams }: PageProps) {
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
  const t = createTranslator({ locale, messages, namespace: "auth" });
  const throttled = String(t.raw("errors.throttled"));

  const phoneOtpEnabled = process.env.NEXT_PUBLIC_PHONE_OTP_ENABLED === "true";

  const labels = {
    title: t("signup.vendorTitle"),
    subtitle: phoneOtpEnabled ? t("signup.vendorSubtitle") : t("signup.vendorSubtitleEmail"),
    phone: {
      countryCode: t("login.countryCode"),
      nationalNumber: t("login.nationalNumber"),
      phoneLabel: t("signup.phoneLabel"),
      phoneHelp: t("signup.phoneHelp"),
      phonePlaceholder: t("login.phonePlaceholder"),
      submit: t("signup.submit"),
      loading: t("loading.submit"),
      required: t("errors.required"),
      invalidPhone: t("errors.invalidPhone"),
      sendFailed: t("errors.sendFailed"),
      throttled,
    },
    email: {
      emailLabel: t("email.emailLabel"),
      passwordLabel: t("email.passwordLabel"),
      submit: t("email.submitSignup"),
      loading: t("loading.submit"),
      required: t("errors.required"),
      invalidEmail: t("errors.invalidEmail"),
      invalidPassword: t("errors.invalidPassword"),
      generic: t("errors.generic"),
      throttled,
      invalidCredentials: t("errors.invalidCredentials"),
      emailNotConfirmed: t("errors.emailNotConfirmed"),
      alreadyRegistered: t("errors.alreadyRegistered"),
      signupConfirmation: t("signup.emailConfirmation"),
    },
    divider: t("signup.divider"),
    emailToggle: t("signup.emailToggle"),
    phoneToggle: t("signup.phoneToggle"),
    phoneComingSoon: t("signup.phoneComingSoon"),
    google: t("signup.google"),
    googleLoading: t("google.loading"),
    loginPrompt: t("signup.hasAccount"),
    loginLink: t("signup.loginLink"),
    genericError: t("errors.generic"),
  };

  return (
    <VendorAuthChrome appName={tCommon("app.name")}>
      <AuthSignupShell
        locale={locale}
        portal="vendor"
        labels={labels}
        defaultNextPath={`/${locale}/onboarding`}
        nextParam={next}
        phoneOtpEnabled={phoneOtpEnabled}
      />
    </VendorAuthChrome>
  );
}
