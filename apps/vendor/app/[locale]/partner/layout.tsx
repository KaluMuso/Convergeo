import { notFound } from "next/navigation";

import { isPartnerADemoEnabled } from "../../../lib/partner-a-demo";
import { RouteMessages } from "../_components/route-messages";

import { PartnerADemoChrome } from "./_components/partner-a-demo-chrome";
import { PartnerADemoProvider } from "./_lib/partner-a-demo-context";

import type { ReactNode } from "react";

type LayoutProps = {
  children: ReactNode;
  params: Promise<{ locale: string }>;
};

export default async function PartnerADemoLayout({ children, params }: LayoutProps) {
  if (!isPartnerADemoEnabled()) {
    notFound();
  }

  const { locale } = await params;

  return (
    <RouteMessages locale={locale} route="partner">
      <PartnerADemoProvider>
        <PartnerADemoChrome locale={locale}>{children}</PartnerADemoChrome>
      </PartnerADemoProvider>
    </RouteMessages>
  );
}
