// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, describe, expect, it, vi } from "vitest";

import orders from "../../../../../../../../../packages/i18n/messages/en/orders.json";

const request = vi.fn();
const refresh = vi.fn();

vi.mock("../../../../../../../lib/api-base-url", () => ({
  getApiBaseUrl: () => "https://api.example.test",
}));

vi.mock("@vergeo/config", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@vergeo/config")>();
  return { ...actual, createApiClient: () => ({ request }) };
});

vi.mock("next/navigation", () => ({
  useRouter: () => ({ refresh }),
}));

import { DisputePageView, type DisputePageLabels } from "./dispute-view";

const labels: DisputePageLabels = {
  title: "Report a problem",
  body: "Tell us what is wrong.",
  holdTrust: "We hold the payment.",
  statusLabel: "Status",
  evidenceLabel: "Photos",
  evidenceHelp: "Add photos",
  addEvidence: "Add photo",
  uploading: "Uploading",
  descriptionLabel: "What went wrong",
  descriptionPlaceholder: "Write here",
  submit: "Send",
  submitting: "Sending",
  success: "Sent",
  error: "Failed",
  back: "Back",
  timelineTitle: "History",
  statusOpen: "Open",
  statusVendorResponded: "Shop replied",
  statusUnderReview: "Being reviewed",
  statusResolvedRefund: "Refunded",
  statusResolvedRelease: "Paid to shop",
  statusResolvedPartial: "Partly refunded",
  statusRejected: "Closed",
};

function renderView(
  initialDispute: Parameters<typeof DisputePageView>[0]["initialDispute"],
  showHoldTrust = true,
) {
  return render(
    <NextIntlClientProvider locale="en" messages={{ orders }}>
      <DisputePageView
        locale="en"
        orderId="ord-1"
        accessToken="token"
        initialDispute={initialDispute}
        labels={labels}
        showHoldTrust={showHoldTrust}
      />
    </NextIntlClientProvider>,
  );
}

afterEach(() => {
  cleanup();
  request.mockReset();
  refresh.mockReset();
});

describe("dispute hold-trust copy", () => {
  it("hides escrow hold copy for unpaid cash on delivery", () => {
    renderView(null, false);
    expect(screen.queryByTestId("dispute-hold-trust")).not.toBeInTheDocument();
    expect(screen.queryByText(labels.holdTrust)).not.toBeInTheDocument();
  });

  it("shows escrow hold copy for paid orders", () => {
    renderView(null, true);
    expect(screen.getByTestId("dispute-hold-trust")).toHaveTextContent(labels.holdTrust);
  });
});

describe("dispute page after opening a dispute", () => {
  it("loads the dispute again, because opening it returns no history", async () => {
    request
      // The open call answers with only the id, order and status.
      .mockResolvedValueOnce({
        dispute_id: "d-1",
        order_id: "ord-1",
        status: "open",
        created: true,
      })
      .mockResolvedValueOnce({
        id: "d-1",
        order_id: "ord-1",
        status: "open",
        evidence_paths: [],
        vendor_response: null,
        admin_decision: null,
        timeline: [
          {
            from_status: null,
            to_status: "open",
            note: "Broken",
            actor: null,
            at: "",
          },
        ],
      });
    renderView(null);
    fireEvent.change(screen.getByLabelText(labels.descriptionLabel), {
      target: { value: "Broken" },
    });
    fireEvent.click(screen.getByRole("button", { name: labels.submit }));

    await waitFor(() => expect(screen.getByText(labels.timelineTitle)).toBeInTheDocument());
    expect(request).toHaveBeenCalledTimes(2);
    expect(request.mock.calls[1]?.[0]).toBe("/disputes/orders/ord-1");
  });

  it("still shows the dispute when loading it again fails after it was saved", async () => {
    request
      .mockResolvedValueOnce({
        dispute_id: "d-1",
        order_id: "ord-1",
        status: "open",
        created: true,
      })
      .mockRejectedValueOnce(new Error("network"));
    renderView(null);
    fireEvent.change(screen.getByLabelText(labels.descriptionLabel), {
      target: { value: "Broken" },
    });
    fireEvent.click(screen.getByRole("button", { name: labels.submit }));

    await waitFor(() => expect(screen.getByText(/Where it is/)).toBeInTheDocument());
    expect(screen.queryByText(labels.error)).not.toBeInTheDocument();
  });

  it("shows a dispute with no history as empty instead of crashing", () => {
    renderView({
      id: "d-1",
      order_id: "ord-1",
      status: "open",
      evidence_paths: [],
      vendor_response: null,
      admin_decision: null,
      timeline: undefined as unknown as [],
    });
    expect(screen.queryByText(labels.timelineTitle)).not.toBeInTheDocument();
    expect(screen.getByText(/Where it is/)).toBeInTheDocument();
  });
});
