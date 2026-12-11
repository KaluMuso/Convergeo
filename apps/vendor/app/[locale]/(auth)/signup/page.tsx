import { loadNamespace, LOCALES, type Locale } from "@vergeo/i18n";
import { createTranslator, type AbstractIntlMessages } from "next-intl";
import { getMessages, setRequestLocale } from "next-intl/server";

import { VendorSignupShell } from "../../onboarding/_components/vendor-signup-shell";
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
  const vendorMessages = await loadNamespace(locale as Locale, "vendor");
  const messages = {
    ...baseMessages,
    auth: authMessages,
    common: commonMessages,
    vendor: vendorMessages,
  } as AbstractIntlMessages;

  const tCommon = createTranslator({ locale, messages, namespace: "common" });
  const tAuth = createTranslator({ locale, messages, namespace: "auth" });
  const tVendor = createTranslator({ locale, messages, namespace: "vendor" });
  const throttled = String(tAuth.raw("errors.throttled"));

  const phoneOtpEnabled = process.env.NEXT_PUBLIC_PHONE_OTP_ENABLED === "true";

  const confirmation = {
    title: tVendor("onboarding.signup.emailConfirmation.title"),
    body: tVendor("onboarding.signup.emailConfirmation.body"),
    sentTo: tVendor("onboarding.signup.emailConfirmation.sentTo"),
    resend: tVendor("onboarding.signup.emailConfirmation.resend"),
    resendIn: tVendor("onboarding.signup.emailConfirmation.resendIn"),
    resendLoading: tVendor("onboarding.signup.emailConfirmation.resendLoading"),
    wrongEmail: tVendor("onboarding.signup.emailConfirmation.wrongEmail"),
    resendFailed: tVendor("onboarding.signup.emailConfirmation.resendFailed"),
    throttled: tVendor("onboarding.signup.emailConfirmation.throttled"),
    generic: tVendor("onboarding.signup.emailConfirmation.generic"),
  };

  const labels = {
    title: tAuth("signup.vendorTitle"),
    subtitle: tAuth("signup.vendorSubtitle"),
    phone: {
      countryCode: tAuth("login.countryCode"),
      nationalNumber: tAuth("login.nationalNumber"),
      phoneLabel: tAuth("signup.phoneLabel"),
      phoneHelp: tAuth("signup.phoneHelp"),
      phonePlaceholder: tAuth("login.phonePlaceholder"),
      submit: tAuth("signup.submit"),
      loading: tAuth("loading.submit"),
      required: tAuth("errors.required"),
      invalidPhone: tAuth("errors.invalidPhone"),
      sendFailed: tAuth("errors.sendFailed"),
      throttled,
    },
    email: {
      emailLabel: tAuth("email.emailLabel"),
      passwordLabel: tAuth("email.passwordLabel"),
      submit: tAuth("email.submitSignup"),
      loading: tAuth("loading.submit"),
      required: tAuth("errors.required"),
      invalidEmail: tAuth("errors.invalidEmail"),
      invalidPassword: tAuth("errors.invalidPassword"),
      generic: tAuth("errors.generic"),
      throttled,
      invalidCredentials: tAuth("errors.invalidCredentials"),
      emailNotConfirmed: tAuth("errors.emailNotConfirmed"),
      alreadyRegistered: tAuth("errors.alreadyRegistered"),
      confirmation,
    },
    divider: tAuth("signup.divider"),
    emailToggle: tAuth("signup.emailToggle"),
    phoneToggle: tAuth("signup.phoneToggle"),
    google: tAuth("signup.google"),
    googleLoading: tAuth("google.loading"),
    loginPrompt: tAuth("signup.hasAccount"),
    loginLink: tAuth("signup.loginLink"),
    genericError: tAuth("errors.generic"),
  };

  return (
    <VendorAuthChrome appName={tCommon("app.name")}>
      <VendorSignupShell
        locale={locale}
        labels={labels}
        defaultNextPath={`/${locale}/onboarding`}
        nextParam={next}
        phoneOtpEnabled={phoneOtpEnabled}
      />
    </VendorAuthChrome>
  );
}
