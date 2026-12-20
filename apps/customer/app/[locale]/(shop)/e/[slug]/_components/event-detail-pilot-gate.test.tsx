// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { describe, expect, it, vi } from "vitest";

import common from "../../../../../../../../packages/i18n/messages/en/common.json";
import events from "../../../../../../../../packages/i18n/messages/en/events.json";

import { EventDetailPilotGate } from "./event-detail-pilot-gate";

vi.mock("../../../_components/pilot-coming-soon", () => ({
  PilotComingSoon: () => <div data-testid="events-coming-soon">coming soon</div>,
}));

describe("EventDetailPilotGate", () => {
  it("renders a friendly gate with the event title when provided", async () => {
    const ui = await EventDetailPilotGate({
      locale: "en",
      slug: "stg-bundle-e2e-event",
      title: "Pilot Expo",
    });
    render(
      <NextIntlClientProvider locale="en" messages={{ common, events }}>
        {ui}
      </NextIntlClientProvider>,
    );
    expect(screen.getByTestId("event-pilot-gate")).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Pilot Expo");
    expect(screen.getByTestId("events-coming-soon")).toBeInTheDocument();
    // Translated copy, not raw keys (Codex finding on #1726).
    expect(screen.getByText(events.detail.pilotGate.body)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: events.detail.pilotGate.home })).toBeInTheDocument();
    expect(screen.queryByText(/events\.detail\.pilotGate/)).not.toBeInTheDocument();
  });
});
