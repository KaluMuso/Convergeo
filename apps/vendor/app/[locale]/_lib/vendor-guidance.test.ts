import { describe, expect, it, vi } from "vitest";

import vendorMessages from "../../../../../packages/i18n/messages/en/vendor.json";
import * as payoutsAvailability from "../../../lib/payouts-availability";
import { buildKycChecklist } from "../onboarding/_lib/kyc-checklist";
import {
  cashToCollectNgwee,
  isBoundByDispatchCutoff,
  needsVendorAction,
  orderNextStep,
  orderTimelineSteps,
} from "../orders/_lib/order-guidance";

import { dispatchCutoffState } from "./dispatch-cutoff";
import { buildHomeTasks, MAX_HOME_TASKS } from "./home-tasks";

import type { KycApplication } from "../onboarding/_lib/types";

// Lusaka = UTC+2: 11:30 UTC is 13:30 in Lusaka.
const at = (utc: string) => new Date(`2026-11-13T${utc}:00.000Z`);

describe("dispatchCutoffState (14:00 Lusaka)", () => {
  it("counts down before the cut-off", () => {
    expect(dispatchCutoffState(at("07:15"))).toEqual({
      phase: "before",
      minutesLeft: 285,
      hours: 4,
      minutes: 45,
      urgent: false,
    });
  });

  it("turns urgent inside the last hour", () => {
    const state = dispatchCutoffState(at("11:30"));
    expect(state).toMatchObject({ phase: "before", minutesLeft: 30, urgent: true });
  });

  it("is after the cut-off at exactly 14:00 and later", () => {
    expect(dispatchCutoffState(at("12:00"))).toEqual({ phase: "after" });
    expect(dispatchCutoffState(at("21:59"))).toEqual({ phase: "after" });
  });

  it("wraps past UTC midnight into the next Lusaka morning", () => {
    // 22:30 UTC = 00:30 Lusaka next day → 13h30 until cut-off.
    expect(dispatchCutoffState(new Date("2026-11-12T22:30:00.000Z"))).toMatchObject({
      phase: "before",
      minutesLeft: 810,
    });
  });
});

describe("dispatchCutoffState on days nothing is dispatched", () => {
  it("is closed all day on a Sunday", () => {
    expect(dispatchCutoffState(new Date("2026-11-15T07:00:00.000Z"))).toEqual({ phase: "closed" });
  });

  it("is closed on a public holiday, in the morning and the afternoon", () => {
    expect(dispatchCutoffState(new Date("2026-12-25T07:00:00.000Z"))).toEqual({ phase: "closed" });
    expect(dispatchCutoffState(new Date("2026-12-29T13:00:00.000Z"))).toEqual({ phase: "closed" });
  });

  it("uses the Lusaka day, not the UTC day", () => {
    // 22:30 UTC on Saturday is 00:30 on Sunday in Lusaka.
    expect(dispatchCutoffState(new Date("2026-11-14T22:30:00.000Z"))).toEqual({ phase: "closed" });
    // 23:00 UTC on Sunday is 01:00 on Monday: the countdown is back.
    expect(dispatchCutoffState(new Date("2026-11-15T23:00:00.000Z"))).toMatchObject({
      phase: "before",
    });
  });

  it("counts down on an ordinary Saturday, the day after a holiday", () => {
    expect(dispatchCutoffState(new Date("2026-12-26T07:00:00.000Z"))).toMatchObject({
      phase: "before",
    });
  });
});

describe("orderNextStep", () => {
  it.each([
    ["placed", "delivery", "confirm"],
    ["confirmed", "delivery", "pack"],
    ["processing", "delivery", "handToRider"],
    ["processing", "pickup", "readyForPickup"],
    ["ready", "pickup", "awaitCollection"],
    ["ready", "delivery", "awaitRider"],
    ["shipped", "delivery", "awaitDelivery"],
    ["delivered", "pickup", "awaitConfirmation"],
    ["completed", "delivery", "done"],
    ["cancelled", "delivery", "cancelled"],
    ["mystery", "delivery", "unknown"],
  ])("%s/%s → %s", (status, fulfilment, expected) => {
    expect(orderNextStep({ status, fulfilment })).toBe(expected);
  });

  it("flags only vendor steps as needing action", () => {
    expect(needsVendorAction({ status: "placed", fulfilment: "pickup" })).toBe(true);
    expect(needsVendorAction({ status: "shipped", fulfilment: "delivery" })).toBe(false);
    expect(needsVendorAction({ status: "cancelled", fulfilment: "delivery" })).toBe(false);
  });

  it("applies the dispatch cut-off to delivery orders not yet with the rider", () => {
    expect(isBoundByDispatchCutoff({ status: "confirmed", fulfilment: "delivery" })).toBe(true);
    expect(isBoundByDispatchCutoff({ status: "confirmed", fulfilment: "pickup" })).toBe(false);
    expect(isBoundByDispatchCutoff({ status: "shipped", fulfilment: "delivery" })).toBe(false);
  });
});

describe("orderTimelineSteps", () => {
  const events = [
    { to_status: "placed", note: null, created_at: "2026-11-13T07:00:00Z" },
    { to_status: "confirmed", note: null, created_at: "2026-11-13T07:10:00Z" },
  ];

  it("marks done / current / upcoming along the delivery path", () => {
    const steps = orderTimelineSteps({
      status: "confirmed",
      fulfilment: "delivery",
      timeline: events,
    });
    expect(steps.map((s) => [s.status, s.state])).toEqual([
      ["placed", "done"],
      ["confirmed", "current"],
      ["processing", "upcoming"],
      ["shipped", "upcoming"],
      ["delivered", "upcoming"],
      ["completed", "upcoming"],
    ]);
    expect(steps[1]?.at).toBe("2026-11-13T07:10:00Z");
  });

  it("uses the pickup path (ready instead of shipped)", () => {
    const steps = orderTimelineSteps({ status: "ready", fulfilment: "pickup", timeline: [] });
    expect(steps.map((s) => s.status)).toContain("ready");
    expect(steps.map((s) => s.status)).not.toContain("shipped");
  });

  it("ends a cancelled order at the cancellation with its reason", () => {
    const steps = orderTimelineSteps({
      status: "cancelled",
      fulfilment: "delivery",
      timeline: [
        ...events,
        { to_status: "cancelled", note: "Out of stock", created_at: "2026-11-13T08:00:00Z" },
      ],
    });
    expect(steps.map((s) => [s.status, s.state])).toEqual([
      ["placed", "done"],
      ["confirmed", "done"],
      ["cancelled", "current"],
    ]);
    expect(steps.at(-1)?.note).toBe("Out of stock");
  });

  it("shows completed as done, never as an open current step", () => {
    const steps = orderTimelineSteps({ status: "completed", fulfilment: "delivery", timeline: [] });
    expect(steps.every((s) => s.state === "done")).toBe(true);
  });
});

function kycApp(overrides: Partial<KycApplication>): KycApplication {
  return {
    vendor_id: "v1",
    vendor_status: "pending_kyc",
    kyc_tier: null,
    kyc_status: "draft",
    tier: null,
    kyc_record_id: null,
    kyc_record_status: null,
    business_name: "Chanda Electronics",
    business_category: "electronics",
    business_archetype: "market_trader",
    momo_phone: "0977123456",
    nrc_path: null,
    selfie_path: null,
    rejection_reason: null,
    rejected_docs: null,
    updated_at: "2026-11-12T00:00:00Z",
    capabilities: {
      wholesale: false,
      organise_events: false,
      directory_verified: false,
    },
    ...overrides,
  };
}

describe("buildKycChecklist", () => {
  it("points a draft vendor at the first missing document", () => {
    const list = buildKycChecklist(kycApp({}));
    expect(list.overall).toBe("draft");
    expect(list.items.find((i) => i.key === "business")?.state).toBe("saved");
    expect(list.items.find((i) => i.key === "nrc")?.state).toBe("not_started");
    expect(list.nextKey).toBe("nrc");
    expect(list.doneCount).toBe(2);
  });

  it("shows every submitted item as under review while the team checks", () => {
    const list = buildKycChecklist(
      kycApp({ kyc_status: "under_review", nrc_path: "a", selfie_path: "b" }),
    );
    expect(list.overall).toBe("pending");
    expect(list.items.map((i) => i.state)).toEqual([
      "under_review",
      "under_review",
      "under_review",
      "under_review",
      "under_review",
    ]);
    expect(list.nextKey).toBeNull();
  });

  it("marks only the rejected document as needing a fix", () => {
    const list = buildKycChecklist(
      kycApp({
        kyc_status: "resubmit",
        nrc_path: "a",
        selfie_path: "b",
        rejected_docs: ["selfie"],
        rejection_reason: "Face not visible",
      }),
    );
    expect(list.overall).toBe("needs_fix");
    expect(list.items.find((i) => i.key === "selfie")?.state).toBe("rejected");
    expect(list.items.find((i) => i.key === "nrc")?.state).toBe("submitted");
    expect(list.items.find((i) => i.key === "review")?.state).toBe("rejected");
    expect(list.nextKey).toBe("selfie");
  });

  it("asks for both photos again when the API names no specific document", () => {
    const list = buildKycChecklist(
      kycApp({
        kyc_status: "rejected",
        momo_phone: null,
        nrc_path: "a",
        selfie_path: "b",
        rejected_docs: null,
      }),
    );
    expect(list.items.find((i) => i.key === "nrc")?.state).toBe("rejected");
    expect(list.items.find((i) => i.key === "selfie")?.state).toBe("rejected");
    // Submitted applications always carried a MoMo number, even though
    // /kyc/status does not echo it back.
    expect(list.items.find((i) => i.key === "momo")?.state).toBe("submitted");
  });

  it("never claims approval without an auditable KYC record", () => {
    const list = buildKycChecklist(
      kycApp({ kyc_status: "approved", kyc_record_id: null, nrc_path: "a", selfie_path: "b" }),
    );
    expect(list.overall).toBe("pending");
    expect(list.items.some((i) => i.state === "approved")).toBe(false);
  });

  it("approves every item when the record exists", () => {
    const list = buildKycChecklist(
      kycApp({ kyc_status: "approved", kyc_record_id: "rec-1", nrc_path: "a", selfie_path: "b" }),
    );
    expect(list.overall).toBe("approved");
    expect(list.items.every((i) => i.state === "approved")).toBe(true);
    expect(list.doneCount).toBe(5);
  });
});

describe("buildHomeTasks", () => {
  const before = dispatchCutoffState(at("07:00"));
  const urgent = dispatchCutoffState(at("11:30"));
  const after = dispatchCutoffState(at("13:00"));

  it("puts a verification fix first, then waiting orders, capped at three", () => {
    const tasks = buildHomeTasks({
      kycOverall: "needs_fix",
      needsActionCount: 2,
      hasDeliveryWaiting: true,
      cutoff: before,
      sellerKind: "products",
    });
    expect(tasks.map((t) => t.key)).toEqual(["kycFix", "ordersWaiting", "catalogueProducts"]);
    expect(tasks).toHaveLength(MAX_HOME_TASKS);
    expect(tasks[1]?.count).toBe(2);
  });

  it("ranks waiting orders above an informational pending review", () => {
    const tasks = buildHomeTasks({
      kycOverall: "pending",
      needsActionCount: 3,
      hasDeliveryWaiting: true,
      cutoff: before,
      sellerKind: "products",
    });
    expect(tasks.map((t) => t.key)).toEqual(["ordersWaiting", "kycPending", "catalogueProducts"]);
  });

  it("does not nag about the cut-off on a day nothing is dispatched", () => {
    const tasks = buildHomeTasks({
      kycOverall: "approved",
      needsActionCount: 1,
      hasDeliveryWaiting: true,
      cutoff: { phase: "closed" },
      sellerKind: "products",
    });
    expect(tasks[0]).toMatchObject({ key: "ordersWaitingClosed" });
    const body = vendorMessages.home.tasks.items.ordersWaitingClosed.body;
    expect(body).not.toMatch(/14:00|today's riders/);
  });

  it("escalates waiting delivery orders in the last hour before 14:00", () => {
    const tasks = buildHomeTasks({
      kycOverall: "approved",
      needsActionCount: 1,
      hasDeliveryWaiting: true,
      cutoff: urgent,
      sellerKind: "products",
    });
    expect(tasks[0]).toMatchObject({ key: "ordersWaitingUrgent", tone: "danger" });
  });

  it("explains the missed cut-off but not for pickup-only queues", () => {
    expect(
      buildHomeTasks({
        kycOverall: "approved",
        needsActionCount: 1,
        hasDeliveryWaiting: true,
        cutoff: after,
        sellerKind: "products",
      })[0]?.key,
    ).toBe("ordersWaitingAfterCutoff");
    expect(
      buildHomeTasks({
        kycOverall: "approved",
        needsActionCount: 1,
        hasDeliveryWaiting: false,
        cutoff: after,
        sellerKind: "products",
      })[0]?.key,
    ).toBe("ordersWaiting");
  });

  it("falls back to catalogue + profile upkeep for an approved, idle vendor", () => {
    const tasks = buildHomeTasks({
      kycOverall: "approved",
      needsActionCount: 0,
      hasDeliveryWaiting: false,
      cutoff: before,
      sellerKind: "services",
    });
    expect(tasks.map((t) => t.key)).toEqual(["catalogueServices", "profile"]);
  });

  it("does not block home on an unknown KYC state", () => {
    const tasks = buildHomeTasks({
      kycOverall: null,
      needsActionCount: 0,
      hasDeliveryWaiting: false,
      cutoff: before,
      sellerKind: "events",
    });
    expect(tasks[0]?.key).toBe("catalogueEvents");
  });

  it("prompts for a payout number after KYC blockers and before waiting orders", () => {
    vi.spyOn(payoutsAvailability, "shouldPromptVendorPayoutMethodOnHome").mockReturnValue(true);
    const tasks = buildHomeTasks({
      kycOverall: "approved",
      payoutMissing: true,
      needsActionCount: 2,
      hasDeliveryWaiting: false,
      cutoff: before,
      sellerKind: "products",
    });
    expect(tasks.map((t) => t.key)).toEqual(["payoutMethod", "ordersWaiting", "catalogueProducts"]);
    expect(tasks[0]).toMatchObject({ href: "/payouts/method", tone: "warning" });
  });

  it("shows payouts pilot info instead of method setup while payouts are off", () => {
    vi.spyOn(payoutsAvailability, "shouldPromptVendorPayoutMethodOnHome").mockReturnValue(false);
    const tasks = buildHomeTasks({
      kycOverall: "approved",
      payoutMissing: true,
      needsActionCount: 0,
      hasDeliveryWaiting: false,
      cutoff: before,
      sellerKind: "products",
    });
    expect(tasks[0]?.key).toBe("payoutsPilot");
    expect(tasks[0]?.href).toBe("/payouts");
  });

  it("hides the payout prompt when a number is set or payout state is unknown", () => {
    expect(
      buildHomeTasks({
        kycOverall: "approved",
        payoutMissing: false,
        needsActionCount: 0,
        hasDeliveryWaiting: false,
        cutoff: before,
        sellerKind: "products",
      }).map((t) => t.key),
    ).not.toContain("payoutMethod");
    expect(
      buildHomeTasks({
        kycOverall: "approved",
        payoutMissing: null,
        needsActionCount: 0,
        hasDeliveryWaiting: false,
        cutoff: before,
        sellerKind: "products",
      }).map((t) => t.key),
    ).not.toContain("payoutMethod");
  });

  it("does not show payout setup while ID verification needs a fix", () => {
    const tasks = buildHomeTasks({
      kycOverall: "needs_fix",
      payoutMissing: true,
      needsActionCount: 1,
      hasDeliveryWaiting: false,
      cutoff: before,
      sellerKind: "products",
    });
    expect(tasks.map((t) => t.key)).toEqual(["kycFix", "ordersWaiting", "catalogueProducts"]);
  });
});

describe("KYC review copy only promises what the system does", () => {
  // KYC decisions have no WhatsApp template (services/api notifications/events.py
  // maps kyc_approved / kyc_rejected to None), so the copy must not name WhatsApp.
  it.each(["en", "fr", "zh", "bem", "nya"])(
    "%s has no WhatsApp promise for KYC review",
    async (locale) => {
      const messages = (await import(`../../../../../packages/i18n/messages/${locale}/vendor.json`))
        .default as {
        onboarding: { checklist: { items: { review: { why: string } } } };
        home: { tasks: { items: { kycPending: { body: string } } } };
      };
      expect(messages.onboarding.checklist.items.review.why).not.toMatch(/WhatsApp/);
      expect(messages.home.tasks.items.kycPending.body).not.toMatch(/WhatsApp/);
    },
  );
});

describe("ready delivery order under courier dispatch", () => {
  it("waits for a rider when ship is hidden, and shows the hand-over step when it is not", () => {
    const base = { status: "ready", fulfilment: "delivery" };
    expect(orderNextStep({ ...base, available_actions: [] })).toBe("waitingForRider");
    expect(needsVendorAction({ ...base, available_actions: [] })).toBe(false);
    expect(isBoundByDispatchCutoff({ ...base, available_actions: [] })).toBe(false);
    expect(orderNextStep({ ...base, available_actions: ["ship"] })).toBe("awaitRider");
    expect(isBoundByDispatchCutoff({ ...base, available_actions: ["ship"] })).toBe(true);
  });
});

describe("cashToCollectNgwee", () => {
  it("is items plus delivery fee, not the fee alone (K150 + K30 = K180)", () => {
    expect(
      cashToCollectNgwee({
        items: [{ unit_price_ngwee: 7500, qty: 2 }],
        delivery_fee_ngwee: 3000,
      }),
    ).toBe(18000);
  });
  it("is just the items when there is no delivery fee", () => {
    expect(
      cashToCollectNgwee({ items: [{ unit_price_ngwee: 5000, qty: 1 }], delivery_fee_ngwee: 0 }),
    ).toBe(5000);
  });
});
