import { loadNamespace, type Locale } from "@vergeo/i18n";
import { LinkButton } from "@vergeo/ui/src/link-button";
import Link from "next/link";
import { createTranslator } from "next-intl";

import { PilotComingSoon } from "../../../_components/pilot-coming-soon";

type EventDetailPilotGateProps = {
  locale: string;
  slug: string;
  title?: string;
};

/**
 * Full-page friendly gate while `events_live` is off (#1662). Direct links and
 * cross-shop rails still land here instead of erroring on ticket purchase.
 */
export async function EventDetailPilotGate({ locale, slug, title }: EventDetailPilotGateProps) {
  const eventsMessages = await loadNamespace(locale as Locale, "events");
  const tEvents = createTranslator({
    locale,
    messages: { events: eventsMessages },
    namespace: "events",
  }) as unknown as (key: string) => string;

  return (
    <article
      className="mx-auto flex w-full max-w-xl flex-col gap-6 px-1 py-8"
      data-testid="event-pilot-gate"
    >
      <Link
        href={`/${locale}`}
        className="w-fit text-sm font-semibold text-primary underline-offset-4 hover:underline focus-visible:outline-none focus-visible:shadow-focusRing"
      >
        {tEvents("detail.pilotGate.home")}
      </Link>

      <header className="space-y-2">
        <p className="text-xs font-semibold uppercase tracking-[0.14em] text-text-3">
          {tEvents("browse.title")}
        </p>
        <h1 className="font-display text-h1 text-display-ink">
          {title?.trim() || tEvents("detail.pilotGate.heading")}
        </h1>
        <p className="text-body text-text-2">{tEvents("detail.pilotGate.body")}</p>
      </header>

      <PilotComingSoon locale={locale} area="events" />

      <LinkButton href={`/${locale}/c/all`} variant="secondary" className="self-start">
        {tEvents("detail.pilotGate.shop")}
      </LinkButton>

      <p className="sr-only" data-event-slug={slug} />
    </article>
  );
}
