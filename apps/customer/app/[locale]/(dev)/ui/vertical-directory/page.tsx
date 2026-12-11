import { loadNamespace, type Locale } from "@vergeo/i18n";
import { notFound } from "next/navigation";

import {
  VerticalDirectoryDemo,
  type VerticalDirectoryDemoLabels,
} from "./_components/vertical-directory-demo";

type PageProps = {
  params: Promise<{ locale: string }>;
  searchParams: Promise<{ chrome?: string }>;
};

function verticalShellDemoEnabled(): boolean {
  return process.env.NEXT_PUBLIC_ENABLE_VERTICAL_SHELL_DEMO === "true";
}

function readString(record: Record<string, unknown> | undefined, key: string): string {
  const value = record?.[key];
  return typeof value === "string" ? value : "";
}

export default async function VerticalDirectoryPreviewPage({ params, searchParams }: PageProps) {
  if (!verticalShellDemoEnabled()) {
    notFound();
  }

  const { locale } = await params;
  const { chrome } = await searchParams;
  const messages = await loadNamespace(locale as Locale, "verticals");
  const chromeMessages = messages.chrome as Record<string, unknown> | undefined;
  const directory = (messages.v2 as { directory?: Record<string, unknown> } | undefined)?.directory;
  const primary = messages.primaryAction as Record<string, string> | undefined;

  const labels: VerticalDirectoryDemoLabels = {
    back: readString(chromeMessages, "back"),
    trustStrip: readString(chromeMessages, "trustStrip"),
    vendorMarkAria: readString(chromeMessages, "vendorMarkAria"),
    demoEyebrow: readString(directory, "demoEyebrow"),
    demoLead: readString(directory, "demoLead"),
    sampleName: readString(directory, "sampleName"),
    sampleDetail: readString(directory, "sampleDetail"),
    sampleLandmark: readString(directory, "sampleLandmark"),
    contactHint: readString(directory, "contactHint"),
    actionLabel: primary?.contact ?? "",
  };

  return (
    <VerticalDirectoryDemo locale={locale} chrome={chrome === "v1" ? "v1" : "v2"} labels={labels} />
  );
}
