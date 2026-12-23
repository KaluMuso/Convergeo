import { loadNamespace, LOCALES, type Locale } from "@vergeo/i18n";
import { setRequestLocale } from "next-intl/server";

import { ExtraMessages } from "../../_components/scoped-messages";

type LayoutProps = {
  children: React.ReactNode;
  params: Promise<{ locale: string }>;
};

/**
 * Ticket purchase is a client component. The shop provider does not carry `events`,
 * so without this the ticket box renders raw key paths (#1824).
 */
export default async function EventDetailLayout({ children, params }: LayoutProps) {
  const { locale } = await params;
  if (!LOCALES.includes(locale as Locale)) {
    return null;
  }
  setRequestLocale(locale);
  const events = await loadNamespace(locale as Locale, "events");
  return <ExtraMessages extra={{ events }}>{children}</ExtraMessages>;
}
