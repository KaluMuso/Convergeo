import { LOCALES } from "@vergeo/i18n";
import { setRequestLocale } from "next-intl/server";

import { adminNavPageMetadata } from "../../../lib/admin-page-metadata";
import { getAdminTranslator } from "../../../lib/admin-translator";
import { AdminBoardLinks } from "../_components/admin-board-links";
import { OversightList } from "../_components/oversight-list";

import type { Metadata } from "next";

type MetaProps = { params: Promise<{ locale: string }> };

export async function generateMetadata({ params }: MetaProps): Promise<Metadata> {
  const { locale } = await params;
  return adminNavPageMetadata(locale, "services");
}

export function generateStaticParams() {
  return LOCALES.map((locale) => ({ locale }));
}

export default async function ServicesPage({ params }: MetaProps) {
  const { locale } = await params;
  setRequestLocale(locale);
  const t = await getAdminTranslator(locale, "admin.boards.views.serviceRequests");
  return (
    <div className="space-y-4">
      <AdminBoardLinks
        links={[
          {
            href: `/${locale}/services/open-requests`,
            label: t("title"),
            anyOf: ["services.read", "services.manage"],
          },
        ]}
      />
      <OversightList kind="services" />
    </div>
  );
}
