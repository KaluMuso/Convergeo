import { LOCALES, type Locale } from "@vergeo/i18n";
import { redirect } from "next/navigation";

type PageProps = {
  params: Promise<{ locale: string }>;
};

/** Returns start from an order — no standalone list page. Send bookmarks here to orders. */
export default async function AccountReturnsRedirect({ params }: PageProps) {
  const { locale } = await params;
  if (!LOCALES.includes(locale as Locale)) {
    return null;
  }
  redirect(`/${locale}/account/orders?from=returns`);
}
