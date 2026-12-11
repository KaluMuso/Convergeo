import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

import enLegal from "../messages/en/legal.json";
import enMarketing from "../messages/en/marketing.json";
import enVendor from "../messages/en/vendor.json";

const messagesRoot = join(fileURLToPath(new URL("../messages", import.meta.url)));

const WORKING_DAY = /1 working day/i;
const INVITE_SIGNUP = /invite/i;
const SAME_DAY_APPROVAL = /same[- ]day/i;

describe("vendor sell copy (C-U20 / B3a)", () => {
  it("unifies sell CTAs (§1)", () => {
    expect(enMarketing.about.cta.sell).toBe("Sell on Convergeo");
    expect(enLegal.footer.links.sell).toBe("Sell on Convergeo");
    expect(enVendor.pitch.hero.primaryCta).toBe("Create seller account");
    expect(enVendor.pitch.cta.button).toBe("Create seller account");
  });

  it("pitch signup step is self-serve, not invite (§4)", () => {
    const signup = enVendor.pitch.howItWorks.steps.signup;
    expect(signup.title).toBe("Create your seller account");
    expect(signup.description).not.toMatch(INVITE_SIGNUP);
    expect(enVendor.pitch.cta.loadingLabel).not.toMatch(INVITE_SIGNUP);
  });

  it("uses 1 working day for KYC expectations (§9)", () => {
    expect(enVendor.pitch.howItWorks.steps.kyc.description).toMatch(WORKING_DAY);
    expect(enVendor.pitch.faq.items.kyc.answer).toMatch(WORKING_DAY);
    expect(enVendor.pitch.howItWorks.steps.kyc.description).not.toMatch(SAME_DAY_APPROVAL);
    expect(enVendor.pitch.faq.items.kyc.answer).not.toMatch(SAME_DAY_APPROVAL);
    expect(enVendor.pitch.kyc.tiers.t1.title).not.toMatch(SAME_DAY_APPROVAL);
  });

  it("standardises MTN/Airtel Mobile Money wording in onboarding KYC (§6)", () => {
    expect(enVendor.onboarding.kyc.legalNameHelp).toMatch(/MTN or Airtel Mobile Money/i);
    expect(enVendor.onboarding.kyc.momoHelp).toMatch(/MTN or Airtel Mobile Money/i);
    expect(enVendor.onboarding.kyc.momoLabel).toBe("Mobile Money number");
    expect(enVendor.onboarding.errors.momoNotFound).toMatch(/Mobile Money account/i);
  });

  it("sell step cites MTN/Airtel Mobile Money without payout-timing promises (§4/§6)", () => {
    const sell = enVendor.pitch.howItWorks.steps.sell.description;
    expect(sell).toMatch(/MTN or Airtel Mobile Money/i);
    expect(sell).not.toMatch(/coming soon/i);
  });

  it.each(["bem", "nya"] as const)(
    "%s marks replaced pitch/onboarding strings with the English-review warning prefix",
    (locale) => {
      const raw = JSON.parse(
        readFileSync(join(messagesRoot, locale, "vendor.json"), "utf8"),
      ) as typeof enVendor;
      const prefixed = [
        raw.pitch.hero.primaryCta,
        raw.pitch.howItWorks.steps.signup.title,
        raw.pitch.howItWorks.steps.kyc.description,
        raw.pitch.howItWorks.steps.sell.description,
        raw.pitch.faq.items.kyc.answer,
        raw.pitch.cta.loadingLabel,
        raw.onboarding.kyc.legalNameHelp,
        raw.onboarding.kyc.momoHelp,
      ];
      for (const value of prefixed) {
        expect(String(value)).toMatch(/^⚠ /);
      }
    },
  );
});
