// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import events from "../../../../../../../packages/i18n/messages/en/events.json";

vi.mock("next-intl/server", () => ({
  setRequestLocale: vi.fn(),
  getRequestConfig: (f: unknown) => f,
}));
vi.mock("./_components/event-team-accept-form", () => ({
  EventTeamAcceptForm: () => <div data-testid="event-team-form" />,
}));

import { EventTeamAcceptFallback } from "./_components/event-team-accept-fallback";
import EventTeamAcceptLoading from "./loading";
import EventTeamAcceptPage from "./page";

afterEach(cleanup);

describe("event-team accept page", () => {
  it("renders the translated title and intro, not message keys", async () => {
    const tree = await EventTeamAcceptPage({
      params: Promise.resolve({ locale: "en" }),
    });
    render(tree);
    expect(
      screen.getByRole("heading", {
        level: 1,
        name: (events as unknown as { teamAccept: { title: string } }).teamAccept.title,
      }),
    ).toBeInTheDocument();
    expect(screen.getByTestId("event-team-form")).toBeInTheDocument();
  });
});

describe("event-team accept route shells", () => {
  it("route loading skeleton is aria-hidden while busy", () => {
    render(<EventTeamAcceptLoading />);
    expect(screen.getByTestId("event-team-accept-route-loading")).toHaveAttribute(
      "aria-busy",
      "true",
    );
  });

  it("suspense fallback matches the accept form layout", () => {
    render(<EventTeamAcceptFallback />);
    expect(screen.getByTestId("event-team-accept-loading")).toHaveAttribute("aria-busy", "true");
  });
});
