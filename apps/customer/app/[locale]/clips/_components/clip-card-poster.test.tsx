// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, describe, expect, it, vi } from "vitest";

import clipsMessages from "../../../../../../packages/i18n/messages/en/clips.json";

// The card's Follow button (pilot, 12 Dec 2026) uses the app router and the
// follow API; neither exists in jsdom, so both are stubbed: signed out, no router.
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));
vi.mock("../../../../lib/engagement-api", () => ({
  hasCustomerSession: vi.fn().mockResolvedValue(false),
  isFollowingVendor: vi.fn().mockResolvedValue(null),
  setVendorFollow: vi.fn().mockResolvedValue(false),
  setClipLike: vi.fn().mockResolvedValue(null),
}));

import { ClipCard } from "./clip-card";

import type { Clip } from "./types";

const CLIP: Clip = {
  id: "c2",
  caption: null,
  poster_url: "https://res.cloudinary.com/demo/c2.webp",
  duration_s: 15,
  renditions: {},
  like_count: 0,
  comment_count: 0,
  view_count: 0,
  published_at: null,
  vendor: { vendor_id: "v1", display_name: "Alpha Traders", slug: "alpha" },
  listings: [],
};

function renderCard(index: number, nearby: boolean) {
  render(
    <NextIntlClientProvider locale="en" messages={{ clips: clipsMessages }} onError={() => {}}>
      <ClipCard
        clip={CLIP}
        index={index}
        active={index === 0}
        playing={false}
        nearby={nearby}
        sizeBytes={null}
        onPlay={() => {}}
      />
    </NextIntlClientProvider>,
  );
}

afterEach(cleanup);

describe("next poster loads before the swipe", () => {
  it("loads the poster of a clip one swipe away straight away", () => {
    renderCard(1, true);

    expect(screen.getByTestId("clip-poster")).toHaveAttribute("loading", "eager");
  });

  it("still renders no poster at all for clips further away", () => {
    renderCard(3, false);

    expect(screen.queryByTestId("clip-poster")).not.toBeInTheDocument();
    expect(screen.getByTestId("clip-poster-placeholder")).toBeInTheDocument();
  });
});
