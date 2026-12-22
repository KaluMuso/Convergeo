import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

const listTicketTypes = vi.fn();

vi.mock("@vergeo/auth/use-session", () => ({
  useSession: () => ({ session: { access_token: "token" }, loading: false }),
}));
vi.mock("../_lib/tickets-client", () => ({
  createTicketsClient: () => ({
    listTicketTypes,
    createTicketType: vi.fn(),
    updateTicketType: vi.fn(),
    deleteTicketType: vi.fn(),
  }),
}));
vi.mock("./allocation-editor", () => ({ AllocationEditor: () => null }));
vi.mock("./pricing-editor", () => ({ PricingEditor: () => null }));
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

import { TicketTypeConfig } from "./ticket-type-config";

afterEach(() => {
  cleanup();
  listTicketTypes.mockReset();
});

describe("TicketTypeConfig (P7 / V095)", () => {
  it("shows retry when ticket types fail to load", async () => {
    const user = userEvent.setup();
    let calls = 0;
    listTicketTypes.mockImplementation(async () => {
      calls += 1;
      if (calls <= 2) throw new Error("network");
      return [];
    });
    render(<TicketTypeConfig locale="en" eventId="evt-1" />);
    expect(await screen.findByTestId("tickets-config-error-state")).toBeTruthy();
    await user.click(screen.getByTestId("tickets-config-error-state-retry"));
    await waitFor(() => expect(listTicketTypes.mock.calls.length).toBeGreaterThanOrEqual(2));
    expect(await screen.findByText("vendor.tickets.empty")).toBeTruthy();
  });

  it("offers add-type CTA with a 44px tap target when the list is empty", async () => {
    listTicketTypes.mockResolvedValue([]);
    render(<TicketTypeConfig locale="en" eventId="evt-1" />);
    const cta = await screen.findByRole("button", { name: "vendor.tickets.addType" });
    expect(cta.className).toMatch(/min-h-11/);
  });
});
