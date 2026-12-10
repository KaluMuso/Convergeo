import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

const request = vi.fn();

vi.mock("@vergeo/auth/use-session", () => ({
  useSession: () => ({ session: { access_token: "token" }, loading: false }),
}));
vi.mock("@vergeo/config", () => ({
  ApiError: class ApiError extends Error {},
  createApiClient: () => ({ request }),
}));
vi.mock("../listings/[id]/edit/_lib/manage-client", () => ({
  createManageClient: () => ({ listListings: vi.fn(async () => []) }),
}));
vi.mock("../services/_lib/services-client", () => ({
  createServicesClient: () => ({ listServices: vi.fn(async () => ({ items: [] })) }),
}));
vi.mock("next-intl", () => ({
  useTranslations: (ns?: string) =>
    Object.assign((key: string) => (ns ? `${ns}.${key}` : key), { has: () => false }),
}));

import VendorRfqPage from "./page";

afterEach(() => {
  cleanup();
  request.mockReset();
});

describe("VendorRfqPage", () => {
  it("shows an error state with retry when loading fails", async () => {
    const user = userEvent.setup();
    request.mockRejectedValueOnce(new Error("network"));
    request.mockResolvedValueOnce({ items: [] });
    render(<VendorRfqPage params={Promise.resolve({ locale: "en" })} />);
    expect(await screen.findByTestId("rfq-error-state")).toBeTruthy();
    await user.click(screen.getByTestId("rfq-error-state-retry"));
    await waitFor(() => expect(request).toHaveBeenCalledTimes(2));
    expect(await screen.findByTestId("rfq-empty-state")).toBeTruthy();
  });

  it("shows an empty state when there are no quote threads", async () => {
    request.mockResolvedValue({ items: [] });
    render(<VendorRfqPage params={Promise.resolve({ locale: "en" })} />);
    expect(await screen.findByTestId("rfq-empty-state")).toBeTruthy();
    expect(screen.getByText("vendor.boards.states.rfq.emptyTitle")).toBeTruthy();
  });
});
