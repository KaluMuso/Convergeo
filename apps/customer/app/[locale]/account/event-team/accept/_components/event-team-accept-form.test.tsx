// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, describe, expect, it, vi } from "vitest";

import events from "../../../../../../../../packages/i18n/messages/en/events.json";

vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams("token=abc"),
}));

import { EventTeamAcceptForm } from "./event-team-accept-form";

afterEach(() => cleanup());

describe("EventTeamAcceptForm (events_collaboration flag ON)", () => {
  it("renders the invite token field with translated labels", () => {
    render(
      <NextIntlClientProvider locale="en" messages={{ events }}>
        <EventTeamAcceptForm />
      </NextIntlClientProvider>,
    );
    const teamAccept = events.teamAccept as { tokenLabel: string; cta: string };
    expect(screen.getByLabelText(teamAccept.tokenLabel)).toHaveValue("abc");
    expect(screen.getByRole("button", { name: teamAccept.cta })).toBeInTheDocument();
  });
});
