import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

const request = vi.fn();

vi.mock("@vergeo/auth/use-session", () => ({
  useSession: () => ({ session: { access_token: "token" }, loading: false }),
}));
vi.mock("@vergeo/config", () => ({ createApiClient: () => ({ request }) }));
vi.mock("@vergeo/ui/src/media/cloudinary-image", () => ({
  CloudinaryImage: () => null,
}));
vi.mock("next-intl", () => ({
  useTranslations: (ns?: string) => (key: string) => (ns ? `${ns}.${key}` : key),
}));

import { VendorReviewsQueue } from "./vendor-reviews-queue";

afterEach(() => {
  cleanup();
  request.mockReset();
});

describe("VendorReviewsQueue", () => {
  it("shows an error state with retry when loading fails", async () => {
    const user = userEvent.setup();
    request.mockRejectedValueOnce(new Error("network"));
    request.mockResolvedValueOnce([]);
    render(<VendorReviewsQueue locale="en" />);
    expect(await screen.findByTestId("reviews-error-state")).toBeTruthy();
    await user.click(screen.getByTestId("reviews-error-state-retry"));
    await waitFor(() => expect(request).toHaveBeenCalledTimes(2));
    expect(await screen.findByTestId("reviews-empty-state")).toBeTruthy();
  });

  it("shows an empty state when there are no reviews", async () => {
    request.mockResolvedValue([]);
    render(<VendorReviewsQueue locale="en" />);
    expect(await screen.findByTestId("reviews-empty-state")).toBeTruthy();
    expect(screen.getByText("vendor.boards.states.reviews.emptyTitle")).toBeTruthy();
  });
});
