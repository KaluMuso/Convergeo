// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { EventPosterExperience } from "./event-poster-experience";
import { isEventPosterExperienceEnabled } from "./event-poster-flags";

import type { EventPosterFlags } from "./event-poster-flags";

afterEach(() => {
  cleanup();
});

const poster = {
  title: "Lusaka Jazz Night",
  imageAlt: "Poster for Lusaka Jazz Night",
  imageSrc: "/images/hero/marketplace-640.webp",
  dateLabel: "Saturday, 20 December 2026, 7:00 pm",
  venueLabel: "Mulungushi International Conference Centre",
  dateAriaLabel: "Date",
  venueAriaLabel: "Venue",
};

const action = {
  priceNgwee: 15_000,
  priceAriaLabel: "Ticket price",
  actionLabel: "Buy tickets",
};

const on: EventPosterFlags = { verticalShellV2: true, eventsLive: true };

describe("isEventPosterExperienceEnabled", () => {
  it("requires both verticalShellV2 and eventsLive", () => {
    expect(isEventPosterExperienceEnabled(on)).toBe(true);
    expect(isEventPosterExperienceEnabled({ verticalShellV2: false, eventsLive: true })).toBe(
      false,
    );
    expect(isEventPosterExperienceEnabled({ verticalShellV2: true, eventsLive: false })).toBe(
      false,
    );
    expect(isEventPosterExperienceEnabled({ verticalShellV2: false, eventsLive: false })).toBe(
      false,
    );
  });
});

describe("EventPosterExperience", () => {
  it("renders the poster hero and a sticky buy-tickets bar when both flags are on", () => {
    render(<EventPosterExperience flags={on} poster={poster} action={action} />);

    expect(screen.getByTestId("vertical-event-poster")).toBeInTheDocument();
    expect(screen.getByTestId("vertical-event-poster-strip")).toHaveClass(
      "v-glass",
      "v-glass--strip",
    );
    expect(screen.getByRole("button", { name: "Buy tickets" })).toBeEnabled();
    expect(screen.getByTestId("vertical-sticky-action-bar")).toHaveClass("v-glass--bar-bottom");
    expect(screen.getByTestId("vertical-action-price")).toHaveTextContent("K150.00");
  });

  it("disables buy tickets when the event is sold out", () => {
    render(
      <EventPosterExperience
        flags={on}
        poster={poster}
        action={{ ...action, actionLabel: "Sold out", actionDisabled: true }}
      />,
    );

    expect(screen.getByRole("button", { name: "Sold out" })).toBeDisabled();
  });

  it("renders nothing when either flag is off", () => {
    const { container, rerender } = render(
      <EventPosterExperience
        flags={{ verticalShellV2: false, eventsLive: true }}
        poster={poster}
        action={action}
      />,
    );
    expect(container).toBeEmptyDOMElement();

    rerender(
      <EventPosterExperience
        flags={{ verticalShellV2: true, eventsLive: false }}
        poster={poster}
        action={action}
      />,
    );
    expect(container).toBeEmptyDOMElement();
    expect(screen.queryByTestId("vertical-event-poster")).not.toBeInTheDocument();
  });

  it("does not ship booking or classifieds UI in this slice", () => {
    const dir = dirname(fileURLToPath(import.meta.url));
    const sources = ["event-poster-experience.tsx", "event-poster-flags.ts", "index.ts"]
      .map((name) => readFileSync(join(dir, name), "utf8"))
      .join("\n")
      .toLowerCase();
    expect(sources).not.toMatch(/classified/);
    expect(sources).not.toMatch(/booking/);
    expect(sources).not.toMatch(/request viewing/);
  });
});

describe("eventsPoster i18n keys", () => {
  const repoRoot = join(dirname(fileURLToPath(import.meta.url)), ...Array(8).fill(".."));
  const locales = ["en", "fr", "zh", "bem", "nya"] as const;

  function posterBlock(locale: string): Record<string, string> {
    const raw = JSON.parse(
      readFileSync(join(repoRoot, "packages/i18n/messages", locale, "verticals.json"), "utf8"),
    ) as { eventsPoster?: Record<string, string> };
    return raw.eventsPoster ?? {};
  }

  it("keeps the same eventsPoster keys in every locale", () => {
    const enKeys = Object.keys(posterBlock("en")).sort();
    expect(enKeys.length).toBeGreaterThan(0);
    for (const locale of locales) {
      expect(Object.keys(posterBlock(locale)).sort()).toEqual(enKeys);
    }
  });

  it("marks bem and nya poster copy as passthrough and translates fr and zh", () => {
    const en = posterBlock("en");
    for (const locale of ["bem", "nya"] as const) {
      for (const value of Object.values(posterBlock(locale))) {
        expect(value.startsWith(":warning:")).toBe(true);
      }
    }
    expect(posterBlock("fr").demoLead).not.toBe(en.demoLead);
    expect(posterBlock("zh").buyTickets).not.toBe(en.buyTickets);
  });
});
