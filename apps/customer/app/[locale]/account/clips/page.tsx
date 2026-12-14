import { loadNamespace, LOCALES, type Locale } from "@vergeo/i18n";
import { notFound } from "next/navigation";
import { setRequestLocale } from "next-intl/server";

import { customerClipsEnabled } from "../../../../lib/customer-clips/flag-server";

import { MyClipsList } from "./_components/my-clips-list";

type PageProps = { params: Promise<{ locale: string }> };

export default async function AccountClipsPage({ params }: PageProps) {
  const { locale } = await params;
  if (!LOCALES.includes(locale as Locale)) return null;
  setRequestLocale(locale);

  if (!(await customerClipsEnabled())) {
    notFound();
  }

  await loadNamespace(locale as Locale, "customerClips");

  return <MyClipsList locale={locale} />;
}
