/* eslint-disable @vergeo/no-hardcoded-strings -- dev-only harness */
import { loadNamespace, type Locale } from "@vergeo/i18n";
import { notFound } from "next/navigation";

import { VerticalShellDemo, type VerticalShellDemoLabels } from "./_components/vertical-shell-demo";

type PageProps = {
  params: Promise<{ locale: string }>;
};

function verticalShellDemoEnabled(): boolean {
  return process.env.NEXT_PUBLIC_ENABLE_VERTICAL_SHELL_DEMO === "true";
}

export default async function VerticalShellPreviewPage({ params }: PageProps) {
  if (!verticalShellDemoEnabled()) {
    notFound();
  }

  const { locale } = await params;
  const messages = await loadNamespace(locale as Locale, "verticals");
  const shell = messages.shell as {
    demoTitle: string;
    demoLead: string;
    scenarioLabel: string;
    priceAria: string;
  };
  const primaryAction = messages.primaryAction as Record<string, string>;
  const demo = messages.demo as VerticalShellDemoLabels["demo"];

  const labels: VerticalShellDemoLabels = {
    shell: {
      demoTitle: shell.demoTitle,
      demoLead: shell.demoLead,
      scenarioLabel: shell.scenarioLabel,
      priceAria: shell.priceAria,
    },
    primaryAction,
    demo,
  };

  return <VerticalShellDemo labels={labels} />;
}
