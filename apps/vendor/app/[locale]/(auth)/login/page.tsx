import { loadNamespace, LOCALES, type Locale } from "@vergeo/i18n";
import { glassClass } from "@vergeo/ui/src/glass";
import { ThemeToggle } from "@vergeo/ui/src/theme-toggle";
import { createTranslator, type AbstractIntlMessages } from "next-intl";
import { getMessages, setRequestLocale } from "next-intl/server";

import { createLoginLabels } from "../../../../../customer/app/[locale]/(auth)/_components/auth-labels";
import { AuthLoginShell } from "../../../../../customer/app/[locale]/(auth)/_components/login-shell";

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
    <div className="flex min-h-dvh flex-col bg-bg">
      <header className={`flex items-center justify-between px-4 py-3 ${glassClass("bar")}`}>
        <p className="font-display text-lg text-display-ink">{tCommon("app.name")}</p>
        <ThemeToggle
          label={tCommon("theme.label")}
          lightLabel={tCommon("theme.light")}
          darkLabel={tCommon("theme.dark")}
          systemLabel={tCommon("theme.system")}
        />
      </header>
      <main className="mx-auto flex w-full max-w-[360px] flex-1 flex-col px-4 py-6 pb-8">
        <div className={`flex flex-col p-5 ${glassClass("card")}`}>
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
        </div>
      </main>
    </div>
  );
}
