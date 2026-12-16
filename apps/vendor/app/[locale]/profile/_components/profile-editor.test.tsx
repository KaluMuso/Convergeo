// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { ApiError } from "@vergeo/config";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ProfileEditor } from "./profile-editor";

import type { VendorProfile } from "../_lib/profile-client";

const mocks = vi.hoisted(() => ({
  session: null as { access_token: string } | null,
  sessionLoading: false,
  profileResponse: null as VendorProfile | Error | null,
  profileDeferred: null as {
    promise: Promise<VendorProfile>;
    resolve: (value: VendorProfile) => void;
    reject: (error: Error) => void;
  } | null,
}));

vi.mock("next/navigation", () => ({
  useParams: () => ({ locale: "en" }),
}));

vi.mock("next-intl", () => ({
  useTranslations: () => (key: string) => key,
}));

vi.mock("next/link", () => ({
  default: ({ href, children, ...rest }: { href: string; children: React.ReactNode }) => (
    <a href={href} {...rest}>
      {children}
    </a>
  ),
}));

vi.mock("@vergeo/auth/use-session", () => ({
  useSession: () => ({
    session: mocks.session,
    loading: mocks.sessionLoading,
  }),
}));

vi.mock("@vergeo/ui/src/toast", () => ({
  notify: { success: vi.fn(), error: vi.fn() },
}));

vi.mock("../../_components/location-picker/location-picker", () => ({
  LocationPicker: () => null,
}));
vi.mock("./brand-theme-editor", () => ({ BrandThemeEditor: () => null }));
vi.mock("./completeness-meter", () => ({ CompletenessMeter: () => null }));
vi.mock("./cover-upload", () => ({ CoverUpload: () => null }));
vi.mock("./hours-editor", () => ({ HoursEditor: () => null }));
vi.mock("./logo-upload", () => ({ LogoUpload: () => null }));
vi.mock("./slug-field", () => ({ SlugField: () => null }));

vi.mock("../_lib/profile-client", () => ({
  createProfileClient: () => ({
    getProfile: vi.fn(async () => {
      if (mocks.profileDeferred) {
        return mocks.profileDeferred.promise;
      }
      if (mocks.profileResponse instanceof Error) {
        throw mocks.profileResponse;
      }
      if (mocks.profileResponse === null) {
        throw new Error("no profile fixture");
      }
      return mocks.profileResponse;
    }),
    updateProfile: vi.fn(),
  }),
}));

const PARTIAL_PROFILE: VendorProfile = {
  vendor_id: "v1",
  slug: "test-shop",
  display_name: "Test",
  description: null,
  logo_url: null,
  cover_url: null,
  whatsapp_msisdn: null,
  preferred_badge: false,
  kyc_tier: 1,
  status: "active",
  hours: {},
  lat: null,
  lng: null,
  landmark: null,
  slug_locked: false,
  previous_slug: null,
  completeness_score: 20,
  completeness: {
    logo: false,
    description: false,
    hours: false,
    location: false,
    badge: false,
  },
};

afterEach(() => {
  cleanup();
  mocks.session = null;
  mocks.sessionLoading = false;
  mocks.profileResponse = null;
  mocks.profileDeferred = null;
});

describe("ProfileEditor", () => {
  it("does not leave the page skeleton when session loading finishes without a token", async () => {
    mocks.sessionLoading = false;
    mocks.session = null;
    render(<ProfileEditor />);
    await waitFor(() => {
      expect(screen.queryByTestId("vendor-page-skeleton")).not.toBeInTheDocument();
    });
    expect(screen.getByTestId("vendor-error-state")).toBeInTheDocument();
    expect(screen.getByTestId("profile-sign-in")).toHaveAttribute("href", "/en/login");
  });

  it("stops showing skeleton when the session clears before profile load completes", async () => {
    let resolve!: (value: VendorProfile) => void;
    const pending = new Promise<VendorProfile>((r) => {
      resolve = r;
    });
    mocks.profileDeferred = {
      promise: pending,
      resolve,
      reject: vi.fn(),
    };
    mocks.session = { access_token: "token" };

    const view = render(<ProfileEditor />);
    expect(screen.getByTestId("vendor-page-skeleton")).toBeInTheDocument();

    mocks.session = null;
    view.rerender(<ProfileEditor />);

    await waitFor(() => {
      expect(screen.queryByTestId("vendor-page-skeleton")).not.toBeInTheDocument();
    });
    expect(screen.getByTestId("profile-sign-in")).toBeInTheDocument();

    resolve(PARTIAL_PROFILE);
    await waitFor(() => {
      expect(screen.queryByTestId("vendor-page-skeleton")).not.toBeInTheDocument();
    });
  });

  it("shows no-shop empty state when the API returns forbidden (no vendor row)", async () => {
    mocks.session = { access_token: "token" };
    mocks.profileResponse = new ApiError("forbidden", "no vendor", { status: 403 });
    render(<ProfileEditor />);
    expect(await screen.findByTestId("profile-no-shop")).toBeInTheDocument();
    expect(screen.getByText("profile.empty.noShop.cta")).toHaveAttribute(
      "href",
      "/en/onboarding/status",
    );
  });

  it("shows partial-shop guidance when profile loads incompletely", async () => {
    mocks.session = { access_token: "token" };
    mocks.profileResponse = PARTIAL_PROFILE;
    render(<ProfileEditor />);
    expect(await screen.findByTestId("profile-partial-shop")).toBeInTheDocument();
    expect(screen.getByText("profile.title")).toBeInTheDocument();
  });

  it("shows load error with retry when the network fails", async () => {
    mocks.session = { access_token: "token" };
    mocks.profileResponse = new ApiError("network_error", "down", { status: 0 });
    render(<ProfileEditor />);
    expect(await screen.findByTestId("profile-load-error")).toBeInTheDocument();
  });

  it("hides the sticker link by default and when the shop is not active", async () => {
    mocks.session = { access_token: "token" };
    mocks.profileResponse = PARTIAL_PROFILE;
    const view = render(<ProfileEditor />);
    await screen.findByText("profile.title");
    expect(screen.queryByTestId("profile-print-sticker")).not.toBeInTheDocument();
    view.unmount();

    mocks.profileResponse = { ...PARTIAL_PROFILE, status: "suspended" };
    render(<ProfileEditor showSticker />);
    await screen.findByText("profile.title");
    expect(screen.queryByTestId("profile-print-sticker")).not.toBeInTheDocument();
  });

  it("shows the sticker link only when the flag is on and the shop is active", async () => {
    mocks.session = { access_token: "token" };
    mocks.profileResponse = PARTIAL_PROFILE;
    render(<ProfileEditor showSticker />);
    expect(await screen.findByTestId("profile-print-sticker")).toHaveAttribute(
      "href",
      "/en/sticker",
    );
  });
});
