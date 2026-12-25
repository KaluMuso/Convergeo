import { LOCALES } from "@vergeo/i18n";
import { setRequestLocale } from "next-intl/server";

import { adminNavPageMetadata } from "../../../../lib/admin-page-metadata";
import { CategoryConfigTabs } from "../_components/CategoryConfigTabs";
import { ConfigPageShell } from "../_components/ConfigPageShell";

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

export default async function CategoriesConfigPage({ params }: PageProps) {
  const { locale } = await params;
  setRequestLocale(locale);

  return (
    <ConfigPageShell
      locale={locale}
      active="categories"
      titleKey="categories.title"
      subtitleKey="categories.subtitle"
    >
      <div className="min-w-0 max-w-full overflow-x-hidden">
        <CategoryConfigTabs />
      </div>
    </ConfigPageShell>
  );
}
