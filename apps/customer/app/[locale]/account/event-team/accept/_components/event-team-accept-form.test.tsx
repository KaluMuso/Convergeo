// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, describe, expect, it, vi } from "vitest";

import events from "../../../../../../../../packages/i18n/messages/en/events.json";

import { EventTeamAcceptForm } from "./event-team-accept-form";

vi.mock("next/navigation", () => ({ useSearchParams: () => new URLSearchParams("token=abc") }));
vi.mock("@vergeo/auth", () => ({
  createBrowserClient: () => ({
    auth: { getSession: async () => ({ data: { session: { access_token: "t" } } }) },
  }),
}));

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function accept(response: Response) {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(response));
  render(
    <NextIntlClientProvider locale="en" messages={{ events }}>
      <EventTeamAcceptForm />
    </NextIntlClientProvider>,
  );
  fireEvent.click(screen.getByRole("button", { name: events.teamAccept.cta }));
}

describe("joining an event team", () => {
  it("takes the helper to that event's scanner", async () => {
    accept(Response.json({ event_id: "evt-1", role: "door", status: "accepted" }));
    const link = await screen.findByRole("link", { name: events.teamAccept.openScanner });
    expect(link.getAttribute("href")).toMatch(/^https?:\/\/[^/]+\/en\/events\/evt-1\/scan$/);
  });

  it("offers no scanner when the invite is refused", async () => {
    accept(Response.json({}, { status: 403 }));
    expect(await screen.findByRole("alert")).toHaveTextContent(events.teamAccept.failed);
    expect(screen.queryByRole("link")).toBeNull();
  });
});
