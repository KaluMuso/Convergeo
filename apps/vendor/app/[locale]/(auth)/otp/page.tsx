import { loadNamespace, LOCALES, type Locale } from "@vergeo/i18n";
import Link from "next/link";
import { redirect } from "next/navigation";
import { createTranslator, type AbstractIntlMessages } from "next-intl";
import { getMessages, setRequestLocale } from "next-intl/server";

import {
  forwardableNextParam,
  maskPhone,
} from "../../../../../customer/app/[locale]/(auth)/_components/auth-utils";
import { OtpForm } from "../../../../../customer/app/[locale]/(auth)/_components/otp-form";

type PageProps = {
  params: Promise<{ locale: string }>;
  searchParams: Promise<{ phone?: string; next?: string; flow?: string }>;
};

export function generateStaticParams() {
  return LOCALES.map((locale) => ({ locale }));
}

export default async function VendorOtpPage({ params, searchParams }: PageProps) {
  const { locale } = await params;
  const { phone, next, flow } = await searchParams;

  if (!LOCALES.includes(locale as Locale)) {
    return null;
  }

  // WhatsApp sign-in is off: the code page is not reachable by a direct link either.
  if (!phone || process.env.NEXT_PUBLIC_PHONE_OTP_ENABLED !== "true") {
    redirect(`/${locale}/login`);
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
  // These labels cross the server→client boundary, so they must be serializable
  // strings, not functions. Client components interpolate the `{…}` placeholders.
  // t.raw returns the literal ICU template (t() would drop unfilled placeholders).
  const throttled = String(t.raw("errors.throttled"));
  const digitLabel = String(t.raw("otp.digitLabel"));
  const resendIn = String(t.raw("otp.resendIn"));
  const signIn = flow === "signin";
  const safeNext = typeof next === "string" ? forwardableNextParam(locale, next) : null;
  const sentMessage = String(t.raw(signIn ? "otp.sentIfAccount" : "otp.sent")).replace(
    "{phone}",
    maskPhone(phone),
  );

  const labels = {
    ariaGroup: t("otp.ariaGroup"),
    digitLabel,
    submit: t("otp.submit"),
    loading: t("loading.verify"),
    resend: t("otp.resend"),
    resendIn,
    changePhone: t("otp.changePhone"),
    wrongCode: t("errors.wrongCode"),
    expired: t("errors.expired"),
    throttled,
    generic: t("errors.generic"),
    sendFailed: t("errors.sendFailed"),
    codeLimit: t("errors.codeLimit"),
    // Email and Google stay as the way back, as on the vendor sign-in page.
    sayHiHint: String(t.raw("otp.sayHiHint")).replace("{resend}", t("otp.resend")),
    sayHiLink: t("otp.sayHiLink"),
    otherSignIn: t("otp.otherSignIn"),
  };

  return (
    <div className="flex min-h-dvh flex-col bg-bg">
      <header className="flex items-center justify-center px-4 py-6">
        <p className="font-display text-lg text-display-ink">{tCommon("app.name")}</p>
      </header>
      <main className="mx-auto flex w-full max-w-[360px] flex-1 flex-col px-4 pb-8">
        <div className="flex w-full flex-col gap-6">
          <header className="space-y-1.5 text-center">
            <h1 className="font-display text-h2 text-display-ink">{t("otp.title")}</h1>
            <p className="font-body text-sm text-text-2">{sentMessage}</p>
          </header>

          <OtpForm
            locale={locale}
            phone={phone}
            labels={labels}
            loginPath="/login"
            portal="vendor"
            defaultNextPath={`/${locale}`}
            nextParam={next}
            signIn={signIn}
          />

          {signIn ? (
            <Link
              href={`/${locale}/signup${safeNext ? `?next=${encodeURIComponent(safeNext)}` : ""}`}
              className="inline-flex min-h-11 items-center justify-center font-body text-sm font-medium text-primary underline-offset-2 hover:underline"
            >
              {t("login.signupLink")}
            </Link>
          ) : null}

          <Link href={`/${locale}/login`} className="sr-only">
            {t("otp.changePhone")}
          </Link>
        </div>
      </main>
    </div>
  );
}
