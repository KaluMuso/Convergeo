// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import clipsMessages from "../../../../../../packages/i18n/messages/en/clips.json";

import { ClipCard } from "./clip-card";

import type { Clip } from "./types";

const push = vi.fn();
const isFollowingVendor = vi.fn();
const setVendorFollow = vi.fn();
const hasCustomerSession = vi.fn();

vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));
vi.mock("../../../../lib/engagement-api", () => ({
  hasCustomerSession: () => hasCustomerSession(),
  isFollowingVendor: (id: string) => isFollowingVendor(id),
  setVendorFollow: (id: string, follow: boolean) => setVendorFollow(id, follow),
  setClipLike: vi.fn(),
}));
vi.mock("@vergeo/ui/src/toast", () => ({ emitToastKey: vi.fn(), notify: { success: vi.fn() } }));

const CLIP: Clip = {
  id: "c1",
  caption: null,
  poster_url: "https://res.cloudinary.com/demo/c1.webp",
  duration_s: 20,
  renditions: {},
  like_count: 0,
  comment_count: 0,
  view_count: 0,
  published_at: null,
  vendor: { vendor_id: "v1", display_name: "Alpha Traders", slug: "alpha" },
  listings: [],
};

function renderCard(nearby = true, clip: Clip = CLIP) {
  render(
    <NextIntlClientProvider locale="en" messages={{ clips: clipsMessages }} onError={() => {}}>
      <ClipCard
        clip={clip}
        index={0}
        active
        playing={false}
        nearby={nearby}
        sizeBytes={null}
        onPlay={() => {}}
      />
    </NextIntlClientProvider>,
  );
}

beforeEach(() => {
  push.mockReset();
  isFollowingVendor.mockReset();
  setVendorFollow.mockReset();
  hasCustomerSession.mockReset();
  hasCustomerSession.mockResolvedValue(false);
});

afterEach(cleanup);

describe("follow the shop from a clip", () => {
  it("links the shop name to the shop page", () => {
    isFollowingVendor.mockResolvedValue(null);
    renderCard();

    expect(screen.getByTestId("clip-vendor-link")).toHaveAttribute("href", "/en/v/alpha");
  });

  it("sends a signed-out shopper to sign in and back", async () => {
    isFollowingVendor.mockResolvedValue(null);
    const user = userEvent.setup();
    renderCard();

    await user.click(screen.getByTestId("vendor-follow"));

    expect(push).toHaveBeenCalledWith(expect.stringMatching(/^\/en\/login\?next=/));
    expect(setVendorFollow).not.toHaveBeenCalled();
  });

  it("follows instead of asking a signed-in shopper to sign in when the list could not be read", async () => {
    isFollowingVendor.mockResolvedValue(null);
    hasCustomerSession.mockResolvedValue(true);
    setVendorFollow.mockResolvedValue(true);
    const user = userEvent.setup();
    renderCard();

    await user.click(screen.getByTestId("vendor-follow"));

    expect(push).not.toHaveBeenCalled();
    expect(setVendorFollow).toHaveBeenCalledWith("v1", true);
    await waitFor(() =>
      expect(screen.getByTestId("vendor-follow")).toHaveAttribute("aria-pressed", "true"),
    );
  });

  it("follows the shop for a signed-in shopper", async () => {
    isFollowingVendor.mockResolvedValue(false);
    setVendorFollow.mockResolvedValue(true);
    const user = userEvent.setup();
    renderCard();

    await waitFor(() => expect(isFollowingVendor).toHaveBeenCalledWith("v1"));
    await user.click(screen.getByTestId("vendor-follow"));

    expect(setVendorFollow).toHaveBeenCalledWith("v1", true);
    await waitFor(() =>
      expect(screen.getByTestId("vendor-follow")).toHaveAttribute("aria-pressed", "true"),
    );
    expect(screen.getByTestId("vendor-follow")).toHaveTextContent("Following");
  });

  it("does not check follows for clips more than one swipe away", () => {
    renderCard(false);

    expect(screen.queryByTestId("vendor-follow")).not.toBeInTheDocument();
    expect(isFollowingVendor).not.toHaveBeenCalled();
  });

  it("shows the shop name as plain text when the shop has no page", () => {
    isFollowingVendor.mockResolvedValue(null);
    renderCard(true, { ...CLIP, vendor: { ...CLIP.vendor, slug: null } });

    expect(screen.queryByTestId("clip-vendor-link")).not.toBeInTheDocument();
    expect(screen.getByText("By Alpha Traders")).toBeInTheDocument();
  });
});
