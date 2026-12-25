import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ApiError } from "@vergeo/config";
import { afterEach, describe, expect, it, vi } from "vitest";

const listTicketTypes = vi.fn();
const createTicketType = vi.hoisted(() => vi.fn());

vi.mock("@vergeo/auth/use-session", () => ({
  useSession: () => ({ session: { access_token: "token" }, loading: false }),
}));
vi.mock("../_lib/tickets-client", () => ({
  createTicketsClient: () => ({
    listTicketTypes,
    createTicketType,
    updateTicketType: vi.fn(),
    deleteTicketType: vi.fn(),
  }),
}));
vi.mock("./allocation-editor", () => ({ AllocationEditor: () => null }));
vi.mock("./pricing-editor", () => ({ PricingEditor: () => null }));
const tVendor = Object.assign((key: string) => `vendor.${key}`, { has: () => true });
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
      if (calls === 1) throw new Error("network");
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

  it("refuses a limit it cannot read instead of removing the limit", async () => {
    const user = userEvent.setup();
    listTicketTypes.mockResolvedValue([]);
    render(<TicketTypeConfig locale="en" eventId="evt-1" />);
    await user.click(await screen.findByRole("button", { name: "vendor.tickets.addType" }));
    await user.type(screen.getByLabelText(/fields\.nameLabel/), "Entry");
    await user.type(screen.getByLabelText(/fields\.priceLabel/), "50.00");
    await user.type(screen.getByLabelText(/fields\.qtyCapLabel/), "0");
    const save = screen.getByRole("button", { name: "vendor.tickets.actions.save" });
    await user.click(save);
    expect(await screen.findByText("vendor.tickets.errors.limitInvalid")).toBeTruthy();
    expect(createTicketType).not.toHaveBeenCalled();

    createTicketType.mockRejectedValue(
      new ApiError("x", "x", {
        status: 422,
        details: { message_key: "vendor.tickets.errors.duplicateFixed" },
      }),
    );
    await user.clear(screen.getByLabelText(/fields\.qtyCapLabel/));
    await user.click(save);
    expect(await screen.findByText("vendor.tickets.errors.duplicateFixed")).toBeTruthy();
  });
});
