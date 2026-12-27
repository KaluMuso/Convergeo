import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ApiError } from "@vergeo/config";
import { afterEach, describe, expect, it, vi } from "vitest";

const client = vi.hoisted(() => ({
  getTeam: vi.fn(),
  getPromos: vi.fn(),
  getAffiliates: vi.fn(),
  createPromo: vi.fn(),
  stopPromo: vi.fn(),
}));
vi.mock("../_lib/dashboard-client", () => ({ createDashboardClient: () => client }));
const translate = Object.assign((key: string) => key, { has: () => true });
vi.mock("next-intl", () => ({ useTranslations: () => translate }));

import { EventOpsPanel } from "./event-ops-panel";

const getToken = () => "token";
const promo = {
  id: "p1",
  code: "SAVE10",
  discount_kind: "percent",
  discount_value: 10,
  max_redemptions: null,
  active: true,
};

function renderPanel(promos: unknown[]) {
  client.getTeam.mockResolvedValue({ members: [], invites: [] });
  client.getAffiliates.mockResolvedValue({ items: [] });
  client.getPromos.mockResolvedValue({ items: promos });
  render(<EventOpsPanel eventId="evt-1" getToken={getToken} locale="en" />);
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("EventOpsPanel promo codes", () => {
  it("stops a code only after the organiser confirms", async () => {
    const user = userEvent.setup();
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
    renderPanel([promo]);
    const stop = await screen.findByRole("button", { name: "promoStopLabel" });
    await user.click(stop);
    expect(client.stopPromo).not.toHaveBeenCalled();

    confirm.mockReturnValue(true);
    client.stopPromo.mockResolvedValue({ ...promo, active: false });
    client.getPromos.mockResolvedValue({ items: [{ ...promo, active: false }] });
    await user.click(stop);
    await waitFor(() => expect(client.stopPromo).toHaveBeenCalledWith("evt-1", "p1"));
    expect(await screen.findByText("promoStopped")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "promoStopLabel" })).toBeNull();
  });

  it("says why a code was refused", async () => {
    const user = userEvent.setup();
    renderPanel([]);
    client.createPromo.mockRejectedValue(
      new ApiError("x", "x", {
        status: 409,
        details: { message_key: "vendor.eventDashboard.ops.codeTaken" },
      }),
    );
    await user.type(await screen.findByLabelText("promoCodePlaceholder"), "SAVE10");
    await user.click(screen.getByRole("button", { name: "promoCta" }));
    expect(await screen.findByText("eventDashboard.ops.codeTaken")).toBeTruthy();
  });
});
