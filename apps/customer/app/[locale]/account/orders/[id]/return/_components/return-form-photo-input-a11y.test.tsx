// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const request = vi.fn();

vi.mock("../../../../../../../lib/api-base-url", () => ({
  getApiBaseUrl: () => "https://api.example.test",
}));

vi.mock("@vergeo/config", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@vergeo/config")>();
  return {
    ...actual,
    createApiClient: () => ({ request }),
    apiErrorSentence: () => undefined,
  };
});

vi.mock("next/navigation", () => ({
  useRouter: () => ({ refresh: vi.fn() }),
}));

import { ReturnForm, type ReturnFormLabels } from "./return-form";

const labels: ReturnFormLabels = {
  title: "Request a return",
  body: "Add a photo.",
  lane1Title: "Broken item",
  lane1Body: "Refund",
  lane2Title: "Changed mind",
  lane2Unavailable: "Not available",
  evidenceLabel: "Photo",
  evidenceHelp: "Required",
  addEvidence: "Add photo",
  uploading: "Uploading",
  breakdownTitle: "Refund",
  breakdownItem: "Item",
  breakdownDelivery: "Delivery",
  breakdownTotal: "Total",
  windowExpired: "Window closed",
  submit: "Submit",
  submitting: "Submitting",
  success: "Sent",
  error: "Failed",
  previewError: "Preview failed",
  previewRetry: "Try again",
  evidenceRequired: "Add a photo first",
  openReturn: "Already open",
  loadingPreview: "Loading return form…",
};

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("ReturnForm photo input a11y", () => {
  it("names the hidden file input from the visible add-photo control", async () => {
    request.mockImplementation((url: string) => {
      if (url.includes("lane=2")) {
        return Promise.reject(new Error("lane2 unavailable"));
      }
      return Promise.resolve({
        lane: 1,
        order_item_id: "item-1",
        order_id: "ord-1",
        within_window: true,
        fee_breakdown: { item_ngwee: 100, delivery_ngwee: 0, total_ngwee: 100 },
      });
    });

    render(<ReturnForm orderId="ord-1" orderItemId="item-1" accessToken="token" labels={labels} />);

    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Add photo" })).toBeInTheDocument();
    });

    const fileInput = screen.getByLabelText("Add photo");
    expect(fileInput).toHaveAttribute("type", "file");
    expect(fileInput).toHaveClass("sr-only");
  });
});
