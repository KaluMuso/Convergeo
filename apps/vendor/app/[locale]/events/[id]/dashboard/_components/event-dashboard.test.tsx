import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

const getEventStats = vi.fn();

vi.mock("@vergeo/auth/use-session", () => ({
  useSession: () => ({ session: { access_token: "token" }, loading: false }),
}));
vi.mock("../_lib/dashboard-client", () => ({
  createDashboardClient: () => ({ getEventStats }),
}));
vi.mock("./event-ops-panel", () => ({
  EventOpsPanel: () => null,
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

import { EventDashboard } from "./event-dashboard";

afterEach(() => {
  cleanup();
  getEventStats.mockReset();
});

const statsFixture = {
  event_id: "evt-1",
  event_status: "published",
  revenue_ngwee: 0,
  sales_by_type: [],
  check_in: { issued: 0, checked_in: 0 },
  escrow: { pending_ngwee: 0, released_ngwee: 0 },
  mass_refund_flagged: false,
  velocity: null,
  acquisition: [],
};

describe("EventDashboard (P7 / V091)", () => {
  it("shows retry when the dashboard fails to load", async () => {
    const user = userEvent.setup();
    let calls = 0;
    getEventStats.mockImplementation(async () => {
      calls += 1;
      if (calls <= 2) throw new Error("network");
      return statsFixture;
    });
    render(<EventDashboard locale="en" eventId="evt-1" />);
    expect(await screen.findByTestId("event-dashboard-error-state")).toBeTruthy();
    await user.click(screen.getByTestId("event-dashboard-error-state-retry"));
    await waitFor(() => expect(getEventStats.mock.calls.length).toBeGreaterThanOrEqual(2));
    expect(await screen.findByText("vendor.eventDashboard.sections.revenue")).toBeTruthy();
  });

  it("shows empty copy when there are no ticket types", async () => {
    getEventStats.mockResolvedValue(statsFixture);
    render(<EventDashboard locale="en" eventId="evt-1" />);
    expect(await screen.findByText("vendor.eventDashboard.empty")).toBeTruthy();
  });
});
