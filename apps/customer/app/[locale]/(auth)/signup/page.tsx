import { loadNamespace, LOCALES, type Locale } from "@vergeo/i18n";
import { createTranslator, type AbstractIntlMessages } from "next-intl";
import { getMessages, setRequestLocale } from "next-intl/server";

import { buildPageMetadata } from "../../../../lib/page-title";
import { AuthSignupShell } from "../_components/login-shell";

import type { Metadata } from "next";

type PageProps = {
  params: Promise<{ locale: string }>;
  searchParams: Promise<{ next?: string }>;
};

export function generateStaticParams() {
  return LOCALES.map((locale) => ({ locale }));
}

export async function generateMetadata({
  params,
}: {
  params: Promise<{ locale: string }>;
}): Promise<Metadata> {
  const { locale } = await params;
  return buildPageMetadata(locale, "auth", "signup.title");
}

export default async function SignupPage({ params, searchParams }: PageProps) {
  const { locale } = await params;
  const { next } = await searchParams;

  if (!LOCALES.includes(locale as Locale)) {
    return null;
  }

  setRequestLocale(locale);
  const baseMessages = await getMessages();
  const authMessages = await loadNamespace(locale as Locale, "auth");
  const messages = { ...baseMessages, auth: authMessages } as AbstractIntlMessages;

  const t = createTranslator({ locale, messages, namespace: "auth" });
  // Serializable string label (client interpolates `{seconds}`) — see auth-labels.ts.
  const throttled = String(t.raw("errors.throttled"));

  const labels = {
    title: t("signup.title"),
    subtitle: t("signup.subtitle"),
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
      codeLimit: t("errors.codeLimit"),
      throttled,
    },
    email: {
      emailLabel: t("email.emailLabel"),
      passwordLabel: t("email.passwordLabel"),
      passwordHelp: t("email.passwordHelp"),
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
    google: t("signup.google"),
    googleLoading: t("google.loading"),
    loginPrompt: t("signup.hasAccount"),
    loginLink: t("signup.loginLink"),
    // Raw: the {terms} and {privacy} placeholders are filled in by the shell, as links.
    termsNotice: String(t.raw("signup.termsNotice")),
    termsLabel: t("signup.termsLabel"),
    privacyLabel: t("signup.privacyLabel"),
    genericError: t("errors.generic"),
  };

  const phoneOtpEnabled = process.env.NEXT_PUBLIC_PHONE_OTP_ENABLED === "true";

  return (
    <AuthSignupShell
      locale={locale}
      labels={labels}
      defaultNextPath={`/${locale}`}
      nextParam={next}
      phoneOtpEnabled={phoneOtpEnabled}
    />
  );
}
