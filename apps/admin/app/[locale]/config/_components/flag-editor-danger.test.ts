import { describe, expect, it } from "vitest";

import { isDangerousFeatureFlag } from "./flag-editor-danger";

describe("isDangerousFeatureFlag", () => {
  it.each([
    "checkout_unverified_contact_phone",
    "payout_auto_enabled",
    "pay_at_door",
    "services_live",
    "events_live",
    "event_paid_tickets_live",
    "event_approval_required",
    "event_ticket_sending_live",
    "zamtel_collections",
    "paid_tiers",
    "wallet",
    "courier_dispatch",
    "event_organiser_advance",
    "vertical_index",
  ])("marks %s as dangerous", (flag) => {
    expect(isDangerousFeatureFlag(flag)).toBe(true);
  });

  it.each(["clips", "public_launch", "web_push"])("marks %s as safe", (flag) => {
    expect(isDangerousFeatureFlag(flag)).toBe(false);
  });
});
