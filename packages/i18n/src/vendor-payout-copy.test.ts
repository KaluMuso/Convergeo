import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

import { deepMergeMessages } from "./deep-merge";
import enMarketing from "../messages/en/marketing.json";
import enVendor from "../messages/en/vendor.json";

const messagesRoot = join(fileURLToPath(new URL("../messages", import.meta.url)));

/** King's exact payout threshold + fee wording (B3a / C-U7). */
export const VENDOR_PAYOUT_PROMISE =
  "When your balance reaches K300, we send it to your Mobile Money within 24 hours. The transfer fee (K8.50) is taken off each payout.";

/** Threshold sentence used where the fee line is shown elsewhere (settled copy, 12 Dec). */
const VENDOR_PAYOUT_THRESHOLD =
  "When your balance reaches K300, we send it to your Mobile Money within 24 hours.";

const TIME_PROMISE = /\b(daily|approves each payout|paid daily)\b/i;

const B3A_VENDOR_KEYS = {
  feeNote: () => enVendor.payouts.feeNote,
  ledgerNote: () => enVendor.payouts.balances.ledgerNote,
  pitchBody: () => enVendor.pitch.payout.body,
  faqAnswer: () => enVendor.pitch.faq.items.payout.answer,
  homePilotBody: () => enVendor.requests.home.payoutsPilot.body,
  homePilotTitle: () => enVendor.requests.home.payoutsPilot.title,
} as const;

describe("vendor payout copy (C-U7 / B3a)", () => {
  it("uses King's exact wording on feeNote and aligned surfaces", () => {
    expect(enVendor.payouts.feeNote).toBe(VENDOR_PAYOUT_PROMISE);
    expect(enVendor.pitch.payout.body).toContain(VENDOR_PAYOUT_PROMISE);
    expect(enVendor.pitch.faq.items.payout.answer).toContain(VENDOR_PAYOUT_PROMISE);
    expect(enVendor.requests.home.payoutsPilot.body).toContain(VENDOR_PAYOUT_PROMISE);
    expect(enMarketing.about.values.fair.body).toContain(VENDOR_PAYOUT_THRESHOLD);
  });

  it("does not promise payout timing on B3a vendor strings", () => {
    for (const [name, read] of Object.entries(B3A_VENDOR_KEYS)) {
      const value = read();
      expect(value, name).not.toMatch(TIME_PROMISE);
    }
  });

  it("reconciles ledgerNote with feeNote (escrow release, not duplicate payout promise)", () => {
    expect(enVendor.payouts.balances.ledgerNote).toMatch(/after the buyer gets it/i);
    expect(enVendor.payouts.balances.ledgerNote).not.toBe(VENDOR_PAYOUT_PROMISE);
  });

  it.each(["bem", "nya"] as const)(
    "%s marks replaced payout strings with the English-review warning prefix",
    (locale) => {
      const raw = JSON.parse(
        readFileSync(join(messagesRoot, locale, "vendor.json"), "utf8"),
      ) as typeof enVendor;
      const prefixed = [
        raw.payouts.feeNote,
        raw.payouts.balances.ledgerNote,
        raw.pitch.payout.body,
        raw.pitch.faq.items.payout.answer,
        raw.requests.home.payoutsPilot.title,
        raw.requests.home.payoutsPilot.body,
      ];
      for (const value of prefixed) {
        expect(value).toMatch(/^⚠ /);
      }
    },
  );

  it.each(["zh"] as const)(
    "%s drops stale payout keys so English merge supplies B3a text",
    (locale) => {
      const raw = JSON.parse(
        readFileSync(join(messagesRoot, locale, "vendor.json"), "utf8"),
      ) as Record<string, unknown>;
      const payouts = raw.payouts as Record<string, unknown> | undefined;
      expect(payouts?.feeNote).toBeUndefined();
      const balances = payouts?.balances as Record<string, unknown> | undefined;
      expect(balances?.ledgerNote).toBeUndefined();

      const pitch = raw.pitch as Record<string, unknown>;
      const payout = pitch.payout as Record<string, unknown>;
      expect(payout.heading).toBeUndefined();
      expect(payout.body).toBeUndefined();
      const faqPayout = (pitch.faq as Record<string, unknown>).items as Record<
        string,
        Record<string, unknown>
      >;
      expect(faqPayout.payout?.answer).toBeUndefined();

      const requests = raw.requests as Record<string, unknown>;
      const home = requests.home as Record<string, unknown>;
      expect(home.payoutsPilot).toBeUndefined();

      const mergedVendor = deepMergeMessages(
        enVendor as Parameters<typeof deepMergeMessages>[0],
        raw as Parameters<typeof deepMergeMessages>[1],
      ) as typeof enVendor;
      expect(mergedVendor.payouts.feeNote).toBe(VENDOR_PAYOUT_PROMISE);
    },
  );

  it.each(["zh"] as const)("%s marketing fair body falls back to English", (locale) => {
    const raw = JSON.parse(
      readFileSync(join(messagesRoot, locale, "marketing.json"), "utf8"),
    ) as Record<string, unknown>;
    const fair = (raw.about as Record<string, unknown>).values as Record<string, unknown>;
    const fairBody = (fair.fair as Record<string, unknown>).body;
    expect(fairBody).toBeUndefined();

    const merged = deepMergeMessages(
      enMarketing as Parameters<typeof deepMergeMessages>[0],
      raw as Parameters<typeof deepMergeMessages>[1],
    ) as typeof enMarketing;
    expect(merged.about.values.fair.body).toContain(VENDOR_PAYOUT_THRESHOLD);
  });

  it("fr carries the K300 threshold and K8.50 fee on every payout surface", () => {
    const read = (ns: string): unknown =>
      JSON.parse(readFileSync(join(messagesRoot, "fr", `${ns}.json`), "utf8"));
    const at = (root: unknown, path: string): string => {
      let node = root;
      for (const part of path.split("/")) node = (node as Record<string, unknown>)[part];
      return String(node);
    };
    const vendor = read("vendor");
    const marketing = read("marketing");
    const withFee = [
      at(vendor, "payouts/feeNote"),
      at(vendor, "requests/home/payoutsPilot/body"),
    ];
    const withThreshold = [
      ...withFee,
      at(vendor, "payouts/balances/ledgerNote"),
      at(marketing, "about/values/fair/body"),
    ];
    for (const value of withThreshold) expect(value).toContain("K300");
    for (const value of withFee) expect(value).toContain("K8.50");
  });
});
