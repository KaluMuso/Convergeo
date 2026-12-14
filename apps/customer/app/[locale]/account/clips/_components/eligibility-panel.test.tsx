// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { describe, expect, it } from "vitest";

import customerClipsMessages from "../../../../../../../packages/i18n/messages/en/customerClips.json";

import { EligibilityPanel } from "./eligibility-panel";

import type { CustomerClipEligibility } from "../../../../../lib/customer-clips/types";

function wrap(ui: React.ReactNode) {
  return (
    <NextIntlClientProvider
      locale="en"
      messages={{ customerClips: customerClipsMessages }}
      onError={() => {}}
    >
      {ui}
    </NextIntlClientProvider>
  );
}

const base: CustomerClipEligibility = {
  eligible: false,
  guidelines_version: "1",
  checks: {
    signed_in: true,
    phone_verified: false,
    account_age: false,
    consent_current: false,
    not_suspended: true,
    feature_enabled: true,
  },
  weekly_cap: 2,
  remaining_this_week: 1,
  window_days: 7,
  clips_suspended_until: null,
};

describe("EligibilityPanel", () => {
  it("marks failing checks and hides continue when ineligible", () => {
    render(wrap(<EligibilityPanel eligibility={base} locale="en" canContinue={false} />));
    expect(screen.getByTestId("eligibility-check-phone_verified")).toHaveAttribute(
      "data-check-ok",
      "false",
    );
    expect(screen.queryByTestId("eligibility-continue")).toBeNull();
  });

  it("shows continue when eligible", () => {
    render(
      wrap(
        <EligibilityPanel
          eligibility={{
            ...base,
            eligible: true,
            checks: {
              ...base.checks,
              phone_verified: true,
              account_age: true,
              consent_current: true,
            },
          }}
          locale="en"
          canContinue
        />,
      ),
    );
    expect(screen.getByTestId("eligibility-continue")).toBeInTheDocument();
  });
});
