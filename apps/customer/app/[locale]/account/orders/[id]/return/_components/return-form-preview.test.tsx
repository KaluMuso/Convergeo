// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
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

import { ReturnForm } from "./return-form";

// Not annotated, so an extra label is allowed; `loadingPreview` arrives with #1693.
const labels = {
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
  evidenceRequired: "Add a photo first",
  statusWaiting: "Waiting for the shop",
  statusAccepted: "Accepted",
  statusRefunded: "Refunded",
  statusNotAccepted: "Not accepted",
  openReturn: "Already open",
  loadingPreview: "Loading",
};

afterEach(() => {
  cleanup();
  request.mockReset();
});

/** Answers after a short delay, like a network, with a new object every time. */
function answerLikeAnApi(url: string) {
  const changeOfMind = url.includes("lane=2");
  return new Promise((resolve) => {
    setTimeout(
      () =>
        resolve({
          within_window: true,
          lane2_eligible: changeOfMind,
          fee_breakdown: changeOfMind ? { refund_ngwee: 12_300 } : {},
        }),
      100,
    );
  });
}

describe("return preview requests", () => {
  it("asks for each lane once and shows the change-of-mind refund", async () => {
    request.mockImplementation(answerLikeAnApi);

    render(<ReturnForm orderId="ord-1" orderItemId="item-1" accessToken="token" labels={labels} />);
    await new Promise((resolve) => setTimeout(resolve, 600));

    expect(request).toHaveBeenCalledTimes(2);
    expect(screen.getByText("K123.00")).toBeInTheDocument();
    expect(screen.queryByText(labels.lane2Unavailable)).not.toBeInTheDocument();
  });
});
