import { loadNamespace, type Locale } from "@vergeo/i18n";
import { NextIntlClientProvider, type AbstractIntlMessages } from "next-intl";
import { getMessages, setRequestLocale } from "next-intl/server";

type SuppliesLayoutProps = {
  children: React.ReactNode;
  params: Promise<{ locale: string }>;
};

/** Adds the `supplies` namespace for this gated route without loading it on every shop page. */
export default async function SuppliesLayout({ children, params }: SuppliesLayoutProps) {
  const { locale } = await params;
  setRequestLocale(locale);
  const [baseMessages, suppliesMessages] = await Promise.all([
    getMessages(),
    loadNamespace(locale as Locale, "supplies"),
  ]);
  const messages = {
    ...baseMessages,
    supplies: suppliesMessages,
  } as AbstractIntlMessages;

  return (
    <NextIntlClientProvider locale={locale} messages={messages}>
      {children}
    </NextIntlClientProvider>
  );
}
