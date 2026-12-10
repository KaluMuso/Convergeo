import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

const request = vi.fn();

vi.mock("@vergeo/auth/use-session", () => ({
  useSession: () => ({ session: { access_token: "token" }, loading: false }),
}));
vi.mock("@vergeo/config", () => ({ createApiClient: () => ({ request }) }));
vi.mock("next-intl", () => ({
  useTranslations: (ns?: string) => (key: string) => (ns ? `${ns}.${key}` : key),
}));

import { VendorDisputesListView } from "./disputes-list";

afterEach(() => {
  cleanup();
  request.mockReset();
});

describe("VendorDisputesListView", () => {
  it("shows an empty state when the vendor has no disputes", async () => {
    request.mockResolvedValue([]);
    render(<VendorDisputesListView locale="en" />);
    expect(await screen.findByTestId("disputes-empty-state")).toBeTruthy();
    expect(screen.getByText("vendor.boards.states.disputes.emptyTitle")).toBeTruthy();
  });

  it("shows an error state with retry when loading fails", async () => {
    const user = userEvent.setup();
    request.mockRejectedValueOnce(new Error("network"));
    request.mockResolvedValueOnce([]);
    render(<VendorDisputesListView locale="en" />);
    expect(await screen.findByTestId("disputes-error-state")).toBeTruthy();
    await user.click(screen.getByTestId("disputes-error-state-retry"));
    await waitFor(() => expect(request).toHaveBeenCalledTimes(2));
    expect(await screen.findByTestId("disputes-empty-state")).toBeTruthy();
  });

  it("links each dispute with a locale-absolute href", async () => {
    request.mockResolvedValue([
      { id: "dsp-1", order_id: "ord-1", status: "open", created_at: "2026-01-01T00:00:00Z" },
    ]);
    render(<VendorDisputesListView locale="nya" />);
    const link = (await screen.findByText("vendor.disputes.list.order")).closest("a");
    expect(link?.getAttribute("href")).toBe("/nya/disputes/dsp-1");
  });
});
