"use client";

import { BaseCard } from "@vergeo/ui/src/vertical-base-card";
import { useState } from "react";

import { EventPosterExperience } from "../../../../(shop)/_components/vertical-experience/events/event-poster-experience";
import { isEventPosterExperienceEnabled } from "../../../../(shop)/_components/vertical-experience/events/event-poster-flags";

import type { EventPosterFlags } from "../../../../(shop)/_components/vertical-experience/events/event-poster-flags";

/** Same-origin brand illustration so the glass strip has something to frost. */
export const DEMO_POSTER_SRC = "/images/hero/marketplace-640.webp";

export type EventPosterDemoLabels = {
  demoEyebrow: string;
  demoLead: string;
  title: string;
  date: string;
  venue: string;
  dateAria: string;
  venueAria: string;
  imageAlt: string;
  aboutTitle: string;
  aboutBody: string;
  priceAria: string;
  buyTickets: string;
  soldOut: string;
  scenarioLabel: string;
  scenarioOn: string;
  scenarioOff: string;
  flagsOff: string;
};

type Props = {
  labels: EventPosterDemoLabels;
};

const TICKET_NGWEE = 15_000;

export function VerticalEventsDemo({ labels }: Props) {
  const [flagsOn, setFlagsOn] = useState(true);
  const flags: EventPosterFlags = {
    verticalShellV2: flagsOn,
    eventsLive: flagsOn,
  };

  const flagField = (
    <label className="flex flex-col gap-1 text-sm text-text-2">
      <span>{labels.scenarioLabel}</span>
      <select
        className="h-11 rounded border border-border bg-surface px-3 text-text"
        value={flagsOn ? "on" : "off"}
        onChange={(event) => setFlagsOn(event.target.value === "on")}
        data-testid="vertical-events-flags"
      >
        <option value="on">{labels.scenarioOn}</option>
        <option value="off">{labels.scenarioOff}</option>
      </select>
    </label>
  );

  if (!isEventPosterExperienceEnabled(flags)) {
    return (
      <div
        className="mx-auto flex min-h-dvh w-full max-w-lg flex-col gap-4 bg-bg px-4 py-4 text-text"
        data-testid="vertical-events-flags-off"
      >
        <p className="m-0 text-sm text-text-2">{labels.flagsOff}</p>
        {flagField}
      </div>
    );
  }

  return (
    <EventPosterExperience
      flags={flags}
      leading={
        <header className="flex flex-col gap-1">
          <p className="m-0 text-sm font-medium uppercase tracking-wide text-text-3">
            {labels.demoEyebrow}
          </p>
          <p className="m-0 text-sm text-text-2">{labels.demoLead}</p>
        </header>
      }
      poster={{
        title: labels.title,
        imageAlt: labels.imageAlt,
        imageSrc: DEMO_POSTER_SRC,
        dateLabel: labels.date,
        venueLabel: labels.venue,
        dateAriaLabel: labels.dateAria,
        venueAriaLabel: labels.venueAria,
        priority: true,
      }}
      action={{
        priceNgwee: TICKET_NGWEE,
        priceAriaLabel: labels.priceAria,
        actionLabel: labels.buyTickets,
      }}
    >
      <BaseCard title={labels.aboutTitle}>
        <p className="m-0">{labels.aboutBody}</p>
      </BaseCard>
      {flagField}
    </EventPosterExperience>
  );
}
