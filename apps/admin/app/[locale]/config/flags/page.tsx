import { LOCALES } from "@vergeo/i18n";
import { setRequestLocale } from "next-intl/server";

import { adminNavPageMetadata } from "../../../../lib/admin-page-metadata";
import { ConfigPageShell } from "../_components/ConfigPageShell";
import { FlagEditor } from "../_components/FlagEditor";

import type { Metadata } from "next";

type PageProps = {
  params: Promise<{ locale: string }>;
};

export async function generateMetadata({ params }: PageProps): Promise<Metadata> {
  const { locale } = await params;
  return adminNavPageMetadata(locale, "config");
}

export function generateStaticParams() {
  return LOCALES.map((locale) => ({ locale }));
}

export default async function FlagsConfigPage({ params }: PageProps) {
  const { locale } = await params;
  setRequestLocale(locale);

  return (
    <ConfigPageShell
      locale={locale}
      active="flags"
      titleKey="flags.title"
      subtitleKey="flags.subtitle"
      glassStickyNav
    >
      <div className="min-w-0 max-w-full overflow-x-hidden">
        <FlagEditor />
      </div>
    </ConfigPageShell>
  );
}
