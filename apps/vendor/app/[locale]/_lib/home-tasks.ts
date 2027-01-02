import { shouldPromptVendorPayoutMethodOnHome } from "../../../lib/payouts-availability";

import type { BusinessType } from "./business-type";
import type { DispatchCutoffState } from "./dispatch-cutoff";

type CountedTask =
  | "returns"
  | "questions"
  | "licences"
  | "lowStock"
  | "photos"
  | "drafts"
  | "serviceDrafts"
  | "eventDrafts";

export type HomeTaskKey =
  | "firstProduct"
  | "firstService"
  | "firstEvent"
  | "completeProfile"
  | "kycFix"
  | "kycFinish"
  | "kycPending"
  | "payoutMethod"
  | "ordersWaiting"
  | "ordersWaitingUrgent"
  | "ordersWaitingAfterCutoff"
  | "ordersWaitingClosed"
  | CountedTask
  | "productsInReview"
  | "profile";

export type HomeTaskTone = "danger" | "warning" | "info" | "neutral";

export type HomeTask = {
  key: HomeTaskKey;
  /** Path after the locale prefix. */
  href: string;
  tone: HomeTaskTone;
  count?: number;
};

export type HomeTaskInput = {
  /** null when the KYC application could not be loaded (never block on it). */
  kycOverall: "draft" | "pending" | "approved" | "needs_fix" | null;
  needsActionCount: number;
  /** Any waiting order is a delivery order (bound by the 14:00 cut-off). */
  hasDeliveryWaiting: boolean;
  cutoff: DispatchCutoffState;
  work?: Partial<Record<CountedTask, number>>;
  profile?: boolean;
  starter?: HomeTask;
  /** true = no payout number on file; false = set; null/omitted = unknown (hide task). */
  payoutMissing?: boolean | null;
  /** Live listings whose canonical product is still pending_moderation. */
  productsInReviewCount?: number;
};

/** Counts include drafts. A failed read is unknown, never an empty catalogue. */
export function catalogueStarter(
  type: BusinessType,
  counts: { products: number | null; services: number | null; events: number | null },
  enabled: { listings: boolean; services: boolean; events: boolean },
  profileComplete: boolean | undefined,
): HomeTask | "bookingsClosed" | undefined {
  const profile: HomeTask = { key: "completeProfile", href: "/profile", tone: "neutral" };
  const closed =
    profileComplete === undefined ? undefined : profileComplete ? "bookingsClosed" : profile;
  switch (type) {
    case "transporter":
      return undefined;
    case "service_provider":
      if (!enabled.services) return closed;
      return counts.services === 0
        ? { key: "firstService", href: "/services/new", tone: "neutral" }
        : undefined;
    case "event_organiser":
      if (!enabled.events) return closed;
      return counts.events === 0
        ? { key: "firstEvent", href: "/events/new", tone: "neutral" }
        : undefined;
    case "shop":
    case "institution":
    case "wholesaler":
      if (!enabled.listings) return profile;
      return counts.products === 0
        ? { key: "firstProduct", href: "/listings/new", tone: "neutral" }
        : undefined;
  }
}

export const MAX_HOME_TASKS = 5;

export function buildHomeTasks(input: HomeTaskInput): HomeTask[] {
  const tasks: HomeTask[] = [];

  if (input.kycOverall === "needs_fix") {
    tasks.push({ key: "kycFix", href: "/onboarding/status", tone: "danger" });
  } else if (input.kycOverall === "draft") {
    tasks.push({ key: "kycFinish", href: "/onboarding", tone: "warning" });
  }

  if (input.needsActionCount > 0) {
    let key: HomeTaskKey = "ordersWaiting";
    let tone: HomeTaskTone = "warning";
    if (input.hasDeliveryWaiting && input.cutoff.phase === "before" && input.cutoff.urgent) {
      key = "ordersWaitingUrgent";
      tone = "danger";
    } else if (input.hasDeliveryWaiting && input.cutoff.phase === "after") {
      key = "ordersWaitingAfterCutoff";
    } else if (input.hasDeliveryWaiting && input.cutoff.phase === "closed") {
      key = "ordersWaitingClosed";
    }
    tasks.push({ key, href: "/orders", tone, count: input.needsActionCount });
  }

  function add(key: CountedTask, href: string, tone: HomeTaskTone = "neutral") {
    const count = input.work?.[key];
    if (count && count > 0) tasks.push({ key, href, tone, count });
  }
  add("returns", "/returns", "warning");
  add("licences", "/onboarding/licences", "warning");
  add("questions", "/questions", "info");
  add("lowStock", "/listings", "warning");
  if (
    input.payoutMissing &&
    input.kycOverall !== "needs_fix" &&
    shouldPromptVendorPayoutMethodOnHome(true)
  ) {
    tasks.push({
      key: "payoutMethod",
      href: "/payouts/method",
      tone: "warning",
    });
  }
  if (input.starter) tasks.push(input.starter);
  add("photos", "/listings");
  add("drafts", "/listings");
  add("serviceDrafts", "/services");
  add("eventDrafts", "/events");
  if (input.profile && input.starter?.href !== "/profile")
    tasks.push({ key: "profile", href: "/profile", tone: "neutral" });

  if ((input.productsInReviewCount ?? 0) > 0) {
    tasks.push({
      key: "productsInReview",
      href: "/listings",
      tone: "warning",
      count: input.productsInReviewCount,
    });
  }

  // Informational only (nothing for the vendor to do), so it ranks after
  // orders that are waiting on them.
  if (input.kycOverall === "pending") {
    tasks.push({ key: "kycPending", href: "/onboarding/status", tone: "info" });
  }

  return tasks.slice(0, MAX_HOME_TASKS);
}
