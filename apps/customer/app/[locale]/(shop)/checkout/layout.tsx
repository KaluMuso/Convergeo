import { loadNamespace, LOCALES, type Locale } from "@vergeo/i18n";
import { setRequestLocale } from "next-intl/server";

import { ExtraMessages } from "../../_components/scoped-messages";

type LayoutProps = {
  children: React.ReactNode;
  params: Promise<{ locale: string }>;
};

/**
 * The shop layout's client provider no longer carries `checkout` (it was ~26 KB on every
 * page). The checkout steps' client components read it, so supply it for the checkout routes only.
 */
export default async function CheckoutLayout({ children, params }: LayoutProps) {
  const { locale } = await params;
  if (!LOCALES.includes(locale as Locale)) {
    return null;
  }
  setRequestLocale(locale);
  const checkout = await loadNamespace(locale as Locale, "checkout");
  // Checkout steps swap between short placeholders and tall forms, so the page keeps a full
  // screen of height (as the shop main used to) and the footer does not jump while steps load.
  return (
    <ExtraMessages extra={{ checkout }}>
      <div className="min-h-svh">{children}</div>
    </ExtraMessages>
  );
}
