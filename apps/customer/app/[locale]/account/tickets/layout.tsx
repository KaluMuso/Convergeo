import { loadNamespace, LOCALES, type Locale } from "@vergeo/i18n";
import { setRequestLocale } from "next-intl/server";

import { ExtraMessages } from "../../_components/scoped-messages";

type LayoutProps = {
  children: React.ReactNode;
  params: Promise<{ locale: string }>;
};

/**
 * The cancel box and the "ticket sent to you" banner are client components. The account
 * provider does not carry `events`, so without this they show raw key paths.
 */
export default async function TicketsLayout({ children, params }: LayoutProps) {
  const { locale } = await params;
  if (!LOCALES.includes(locale as Locale)) {
    return null;
  }
  setRequestLocale(locale);
  const events = await loadNamespace(locale as Locale, "events");
  return <ExtraMessages extra={{ events }}>{children}</ExtraMessages>;
}
