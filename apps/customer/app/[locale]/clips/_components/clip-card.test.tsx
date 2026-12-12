// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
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
  id: "c1",
  caption: "Ankara dress",
  poster_url: "https://res.cloudinary.com/demo/c1.webp",
  duration_s: 20,
  renditions: {
    "480p": { url: "https://res.cloudinary.com/demo/c1_480.mp4", width: 480, bytes: 1_900_000 },
  },
  like_count: 0,
  comment_count: 0,
  view_count: 0,
  published_at: null,
  vendor: { vendor_id: "v1", display_name: "Alpha Traders", slug: "alpha" },
  listings: [],
};

function renderCard(playing: boolean, onPlay = vi.fn()) {
  render(
    <NextIntlClientProvider locale="en" messages={{ clips: clipsMessages }} onError={() => {}}>
      <ClipCard
        clip={CLIP}
        index={0}
        active
        playing={playing}
        nearby
        sizeBytes={1_900_000}
        onPlay={onPlay}
      />
    </NextIntlClientProvider>,
  );
  return onPlay;
}

afterEach(cleanup);

describe("tap anywhere on the poster", () => {
  it("starts the clip from a tap on the poster, not only the play button", async () => {
    const user = userEvent.setup();
    const onPlay = renderCard(false);

    await user.click(screen.getByTestId("clip-poster-tap"));

    expect(onPlay).toHaveBeenCalledWith("c1");
  });

  it("keeps the wide tap area out of the keyboard and screen reader path", () => {
    renderCard(false);

    const tapArea = screen.getByTestId("clip-poster-tap");
    expect(tapArea).toHaveAttribute("tabindex", "-1");
    expect(tapArea).toHaveAttribute("aria-hidden", "true");
    // The labelled play button is still the one accessible control.
    expect(screen.getByRole("button", { name: "Play clip" })).toBeInTheDocument();
  });

  it("removes the tap area while the clip plays", () => {
    renderCard(true);

    expect(screen.queryByTestId("clip-poster-tap")).not.toBeInTheDocument();
  });
});
