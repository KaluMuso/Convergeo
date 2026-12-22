import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

const getEventRoster = vi.fn();

vi.mock("@vergeo/auth/use-session", () => ({
  useSession: () => ({ session: { access_token: "token" }, loading: false }),
}));
vi.mock("../_lib/roster-client", () => ({
  createRosterClient: () => ({ getEventRoster, downloadRosterCsv: vi.fn() }),
}));
const tVendor = (key: string) => `vendor.${key}`;
const tCommon = (key: string) => `common.${key}`;
vi.mock("next-intl", () => ({
  useTranslations: (ns?: string) => (ns === "common" ? tCommon : tVendor),
}));
vi.mock("next/link", () => ({
  default: ({ href, children }: { href: string; children: React.ReactNode }) => (
    <a href={href}>{children}</a>
  ),
}));

import { RosterView } from "./roster-view";

afterEach(() => {
  cleanup();
  getEventRoster.mockReset();
});

describe("RosterView (P7 / V093)", () => {
  it("shows retry when roster loading fails", async () => {
    const user = userEvent.setup();
    let calls = 0;
    getEventRoster.mockImplementation(async () => {
      calls += 1;
      if (calls <= 2) throw new Error("network");
      return {
        total: 0,
        checked_in: 0,
        truncated: false,
        attendees: [],
      };
    });
    render(<RosterView locale="en" eventId="evt-1" />);
    expect(await screen.findByTestId("event-roster-error-state")).toBeTruthy();
    await user.click(screen.getByTestId("event-roster-error-state-retry"));
    await waitFor(() => expect(getEventRoster.mock.calls.length).toBeGreaterThanOrEqual(2));
    expect(await screen.findByText("vendor.eventRoster.empty")).toBeTruthy();
  });

  it("exposes a full-height download control when attendees exist", async () => {
    getEventRoster.mockResolvedValue({
      total: 2,
      checked_in: 1,
      truncated: false,
      attendees: [
        {
          ticket_id: "t1",
          instance_id: "i1",
          starts_at: "2026-06-01T18:00:00Z",
          holder_name: "Ada",
          ticket_type_name: "GA",
          status: "issued",
        },
      ],
    });
    render(<RosterView locale="en" eventId="evt-1" />);
    const download = await screen.findByRole("button", { name: "vendor.eventRoster.downloadCsv" });
    expect(download.className).toMatch(/min-h-11/);
  });
});
