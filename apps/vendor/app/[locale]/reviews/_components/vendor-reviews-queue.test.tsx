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
vi.mock("@vergeo/ui/src/media/cloudinary-image", () => ({
  CloudinaryImage: ({ publicId }: { publicId: string }) => <span data-testid={publicId} />,
}));
vi.mock("next-intl", () => ({
  useTranslations: (ns?: string) => (key: string) => (ns ? `${ns}.${key}` : key),
}));

import { VendorReviewsQueue } from "./vendor-reviews-queue";

afterEach(() => {
  sessionState.value = { session: { access_token: "token" }, loading: false };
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

  it("keeps the loading skeleton, not the empty state, while the session resolves (#1606)", () => {
    sessionState.value = { session: null, loading: true };
    render(<VendorReviewsQueue />);
    expect(screen.queryByTestId("reviews-empty-state")).toBeNull();
    expect(request).not.toHaveBeenCalled();
  });

  it("sizes review photos by their wrapper, so each stays a thumbnail", async () => {
    request.mockResolvedValueOnce([
      {
        id: "r1",
        order_item_id: "i1",
        rating: 5,
        body: "Great",
        photos: ["reviews/one"],
        vendor_reply: null,
        vendor_reply_at: null,
        reply_editable_until: null,
        item_title: "Phone",
        created_at: "2026-12-16T10:00:00Z",
      },
    ]);
    render(<VendorReviewsQueue locale="en" />);
    const box = (await screen.findByTestId("reviews/one")).parentElement;
    expect(box?.className).toContain("size-16 shrink-0");
  });

  it("shows the stored masked reply, not the typed text, after saving (#1604)", async () => {
    const user = userEvent.setup();
    const review = {
      id: "r1",
      order_item_id: "i1",
      rating: 5,
      body: "Great",
      photos: [],
      vendor_reply: null,
      vendor_reply_at: null,
      reply_editable_until: null,
      item_title: "Phone",
      created_at: "2026-12-16T10:00:00Z",
    };
    request.mockResolvedValueOnce([review]);
    request.mockResolvedValueOnce({
      ...review,
      vendor_reply: "Call [contact or link removed]",
      vendor_reply_at: "2026-12-16T12:03:14Z",
      reply_editable_until: "2099-01-01T00:00:00Z",
    });
    render(<VendorReviewsQueue locale="en" />);
    const box = (await screen.findByRole("textbox")) as HTMLTextAreaElement;
    await user.type(box, "Call 0961111111");
    await user.click(screen.getByRole("button", { name: "vendor.reviews.actions.submit" }));
    await waitFor(() => expect(request).toHaveBeenCalledTimes(2));
    await waitFor(() =>
      expect((screen.getByRole("textbox") as HTMLTextAreaElement).value).toBe(
        "Call [contact or link removed]",
      ),
    );
    expect(screen.queryByDisplayValue(/0961111111/)).toBeNull();
  });
});
