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

  it("keeps the loading skeleton, not the empty state, while the session resolves (#1606)", () => {
    sessionState.value = { session: null, loading: true };
    render(<VendorReturnsQueue locale="en" />);
    expect(screen.queryByTestId("returns-empty-state")).toBeNull();
    expect(request).not.toHaveBeenCalled();
  });
});
