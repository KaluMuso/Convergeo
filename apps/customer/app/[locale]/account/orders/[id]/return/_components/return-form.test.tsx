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
  request.mockReset();
});

describe("return form states", () => {
  it("shows a loading status until preview data arrives", async () => {
    request.mockImplementation((url: string) => {
      if (url.includes("lane=2")) {
        return Promise.reject(new Error("lane2 unavailable"));
      }
      return new Promise((resolve) => {
        setTimeout(
          () =>
            resolve({
              lane: 1,
              order_item_id: "item-1",
              order_id: "ord-1",
              within_window: true,
              fee_breakdown: { item_ngwee: 100, delivery_ngwee: 0, total_ngwee: 100 },
            }),
          30,
        );
      });
    });

    render(<ReturnForm orderId="ord-1" orderItemId="item-1" accessToken="token" labels={labels} />);

    expect(screen.getByRole("status")).toHaveTextContent(labels.loadingPreview);

    await waitFor(() => {
      expect(screen.queryByRole("status")).not.toBeInTheDocument();
    });
  });

  it("surfaces a preview error when the API fails", async () => {
    request.mockRejectedValue(new Error("network"));

    render(<ReturnForm orderId="ord-1" orderItemId="item-1" accessToken="token" labels={labels} />);

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(labels.previewError);
    });
    expect(screen.getByRole("button", { name: labels.previewRetry })).toBeInTheDocument();
  });
});
