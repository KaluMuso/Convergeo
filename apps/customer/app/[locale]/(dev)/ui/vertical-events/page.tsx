import { loadNamespace, type Locale } from "@vergeo/i18n";
import { notFound } from "next/navigation";

import { VerticalEventsDemo, type EventPosterDemoLabels } from "./_components/vertical-events-demo";

type PageProps = {
  params: Promise<{ locale: string }>;
};

function verticalEventsDemoEnabled(): boolean {
  return process.env.NEXT_PUBLIC_ENABLE_VERTICAL_EVENTS_DEMO === "true";
}

export default async function VerticalEventsPreviewPage({ params }: PageProps) {
  if (!verticalEventsDemoEnabled()) {
    notFound();
  }

  const { locale } = await params;
  const messages = await loadNamespace(locale as Locale, "verticals");
  const poster = messages.eventsPoster as EventPosterDemoLabels;

  return <VerticalEventsDemo labels={poster} />;
}
