// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { describe, expect, it, vi } from "vitest";

import { ReturnForm, type ReturnFormLabels } from "./return-form";

vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh: vi.fn() }) }));
vi.mock("../../../../../../../lib/api-base-url", () => ({
  getApiBaseUrl: () => "http://api.test",
}));
// One stable client: the form re-reads its preview whenever the client identity changes.
const client = {
  request: () =>
    Promise.resolve({
      lane: 1,
      order_item_id: "i1",
      order_id: "o1",
      within_window: true,
      fee_breakdown: { item_ngwee: 1000, delivery_ngwee: 0, total_ngwee: 1000 },
    }),
};
vi.mock("@vergeo/config", () => ({
  apiErrorSentence: () => undefined,
  createApiClient: () => client,
}));

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

const LABELS: ReturnFormLabels = {
  title: "t",
  body: "b",
  lane1Title: "l1",
  lane1Body: "l1b",
  lane2Title: "l2",
  lane2Unavailable: "l2u",
  evidenceLabel: "ev",
  evidenceHelp: "evh",
  addEvidence: "add",
  uploading: "up",
  breakdownTitle: "bt",
  breakdownItem: "bi",
  breakdownDelivery: "bd",
  breakdownTotal: "bto",
  windowExpired: "we",
  submit: "submit",
  submitting: "submitting",
  success: "success",
  error: "error",
  evidenceRequired: "evr",
  statusWaiting: "waiting-line",
  statusAccepted: "accepted-line",
  statusRefunded: "refunded-line",
  statusNotAccepted: "not-accepted-line",
  openReturn: "open-return-line",
};

async function mount(existingStatus: string | null) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  await act(async () => {
    root.render(
      <ReturnForm
        orderId="o1"
        orderItemId="i1"
        accessToken="tok"
        existingStatus={existingStatus}
        labels={LABELS}
      />,
    );
  });
  return host;
}

describe("ReturnForm existing return status", () => {
  it("keeps the form available after a rejected return so the buyer can try again", async () => {
    const host = await mount("rejected");
    expect(host.querySelector('[data-testid="return-status"]')?.textContent).toBe(
      "not-accepted-line",
    );
    expect(host.querySelector("form")).not.toBeNull();
  });

  it.each(["requested", "awaiting_hand_refund", "completed"])(
    "replaces the form while a %s return is on the item",
    async (status) => {
      const host = await mount(status);
      expect(host.querySelector('[data-testid="return-status"]')).not.toBeNull();
      expect(host.querySelector("form")).toBeNull();
    },
  );
});
