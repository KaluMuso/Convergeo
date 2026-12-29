import "@testing-library/jest-dom/vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

const request = vi.fn();
const sessionState = vi.hoisted(() => ({
  value: { session: { access_token: "token" } as { access_token: string } | null, loading: false },
}));

vi.mock("@vergeo/auth/use-session", () => ({
  useSession: () => sessionState.value,
}));
vi.mock("@vergeo/config", () => ({ createApiClient: () => ({ request }) }));
vi.mock("next-intl", () => ({
  useTranslations: (ns?: string) => (key: string) => (ns ? `${ns}.${key}` : key),
}));

import { VendorReturnsQueue } from "./returns-queue";

afterEach(() => {
  sessionState.value = { session: { access_token: "token" }, loading: false };
  cleanup();
  request.mockReset();
});

describe("VendorReturnsQueue", () => {
  it("shows an error state with retry when loading fails", async () => {
    const user = userEvent.setup();
    request.mockRejectedValueOnce(new Error("network"));
    request.mockResolvedValueOnce([]);
    render(<VendorReturnsQueue locale="en" />);
    expect(await screen.findByTestId("returns-error-state")).toBeTruthy();
    await user.click(screen.getByTestId("returns-error-state-retry"));
    await waitFor(() => expect(request).toHaveBeenCalledTimes(2));
    expect(await screen.findByTestId("returns-empty-state")).toBeTruthy();
  });

  it("shows an empty state when the vendor queue is empty", async () => {
    request.mockResolvedValue([]);
    render(<VendorReturnsQueue locale="en" />);
    expect(await screen.findByTestId("returns-empty-state")).toBeTruthy();
    expect(screen.getByText("vendor.boards.states.returns.emptyTitle")).toBeTruthy();
  });

  it("shows accept failures on the return card and in the confirm sheet", async () => {
    const user = userEvent.setup();
    const item = {
      id: "ret-1",
      order_id: "11111111-2222-3333-4444-555555555555",
      order_item_id: "oi-1",
      lane: 1,
      status: "pending_vendor",
      fee_breakdown: { total_ngwee: 2500 },
      evidence_count: 0,
      item_title: "Test widget",
      item_qty: 1,
      created_at: "2026-12-11T08:00:00.000Z",
    };
    request.mockResolvedValueOnce([item]);
    request.mockRejectedValueOnce(new Error("fail"));
    render(<VendorReturnsQueue locale="en" />);
    await screen.findByText("vendor.returns.card.item");
    await user.click(screen.getByRole("button", { name: "vendor.returns.actions.accept" }));
    await user.click(screen.getByRole("button", { name: "vendor.returns.confirm.acceptCta" }));
    expect(await screen.findByTestId("returns-confirm-error")).toHaveTextContent(
      "vendor.returns.errors.actionFailed",
    );
    await user.click(screen.getByRole("button", { name: "vendor.returns.confirm.cancel" }));
    expect(screen.getByTestId("returns-action-error")).toHaveTextContent(
      "vendor.returns.errors.actionFailed",
    );
  });

  it("keeps the loading skeleton, not the empty state, while the session resolves (#1606)", () => {
    sessionState.value = { session: null, loading: true };
    render(<VendorReturnsQueue locale="en" />);
    expect(screen.queryByTestId("returns-empty-state")).toBeNull();
    expect(request).not.toHaveBeenCalled();
  });
});
