// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { NextIntlClientProvider } from "next-intl";
import { beforeEach, describe, expect, it, vi } from "vitest";

import customerClipsMessages from "../../../../../../../packages/i18n/messages/en/customerClips.json";

import { ShareClipFlow } from "./share-clip-flow";

const eligibility = vi.fn();
const consent = vi.fn();

vi.mock("@vergeo/auth/use-session", () => ({
  useSession: () => ({
    session: { access_token: "token" },
    loading: false,
  }),
}));

vi.mock("../../../../../lib/customer-clips/client", () => ({
  createCustomerClipsClient: () => ({
    eligibility,
    consent,
    create: vi.fn(),
  }),
}));

vi.mock("next/dynamic", () => ({
  default: () => {
    return function DynamicStub() {
      return <div data-testid="share-upload-stub" />;
    };
  },
}));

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

describe("ShareClipFlow gating", () => {
  beforeEach(() => {
    eligibility.mockReset();
    consent.mockReset();
  });

  it("shows eligibility panel when not eligible", async () => {
    eligibility.mockResolvedValue({
      eligible: false,
      guidelines_version: "2",
      checks: {
        signed_in: true,
        consent_current: true,
        phone_verified: false,
        account_age: true,
        not_suspended: true,
        feature_enabled: true,
      },
      weekly_cap: 2,
      remaining_this_week: 2,
      window_days: 7,
      clips_suspended_until: null,
    });
    render(wrap(<ShareClipFlow locale="en" />));
    await waitFor(() => {
      expect(screen.getByTestId("customer-clip-eligibility")).toBeInTheDocument();
    });
  });

  it("shows consent form when guidelines missing", async () => {
    eligibility.mockResolvedValue({
      eligible: false,
      guidelines_version: "2",
      checks: {
        signed_in: true,
        consent_current: false,
        phone_verified: true,
        account_age: true,
        not_suspended: true,
        feature_enabled: true,
      },
      weekly_cap: 2,
      remaining_this_week: 2,
      window_days: 7,
      clips_suspended_until: null,
    });
    render(wrap(<ShareClipFlow locale="en" />));
    await waitFor(() => {
      expect(screen.getByTestId("share-clip-consent")).toBeInTheDocument();
    });
    const user = userEvent.setup();
    await user.click(screen.getByTestId("share-consent-adult"));
    await user.click(screen.getByTestId("share-consent-guidelines"));
    consent.mockResolvedValue({ guidelines_version: "2", accepted_at: "now" });
    eligibility.mockResolvedValueOnce({
      eligible: true,
      guidelines_version: "2",
      checks: {
        signed_in: true,
        consent_current: true,
        phone_verified: true,
        account_age: true,
        not_suspended: true,
        feature_enabled: true,
      },
      weekly_cap: 2,
      remaining_this_week: 2,
      window_days: 7,
      clips_suspended_until: null,
    });
    await user.click(screen.getByTestId("share-consent-submit"));
    await waitFor(() => {
      expect(consent).toHaveBeenCalled();
    });
  });

  it("skips to upload when already eligible", async () => {
    eligibility.mockResolvedValue({
      eligible: true,
      guidelines_version: "1",
      checks: {
        signed_in: true,
        consent_current: true,
        phone_verified: true,
        account_age: true,
        not_suspended: true,
        feature_enabled: true,
      },
      weekly_cap: 2,
      remaining_this_week: 2,
      window_days: 7,
      clips_suspended_until: null,
    });
    render(wrap(<ShareClipFlow locale="en" />));
    await waitFor(() => {
      expect(screen.getByTestId("share-upload-stub")).toBeInTheDocument();
    });
  });
});
