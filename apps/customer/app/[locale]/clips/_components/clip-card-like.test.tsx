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
const setClipLike = vi.fn();

vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));
vi.mock("../../../../lib/engagement-api", () => ({
  hasCustomerSession: vi.fn().mockResolvedValue(false),
  isFollowingVendor: vi.fn().mockResolvedValue(null),
  setVendorFollow: vi.fn().mockResolvedValue(false),
  setClipLike: (id: string, like: boolean) => setClipLike(id, like),
}));

const CLIP: Clip = {
  id: "c1",
  caption: null,
  poster_url: "https://res.cloudinary.com/demo/c1.webp",
  duration_s: 20,
  renditions: {},
  like_count: 4,
  comment_count: 0,
  view_count: 9,
  published_at: null,
  vendor: { vendor_id: "v1", display_name: "Alpha Traders", slug: "alpha" },
  listings: [],
};

function renderCard() {
  render(
    <NextIntlClientProvider locale="en" messages={{ clips: clipsMessages }} onError={() => {}}>
      <ClipCard
        clip={CLIP}
        index={0}
        active
        playing={false}
        nearby={false}
        sizeBytes={null}
        onPlay={() => {}}
      />
    </NextIntlClientProvider>,
  );
}

beforeEach(() => {
  push.mockReset();
  setClipLike.mockReset();
  window.localStorage.clear();
});

afterEach(cleanup);

describe("like a clip", () => {
  it("shows the like count on the heart", () => {
    renderCard();

    expect(screen.getByTestId("clip-like-button")).toHaveAttribute("aria-pressed", "false");
    expect(screen.getByTestId("clip-like-count")).toHaveTextContent("4 likes");
    expect(screen.getByText("9 views")).toBeInTheDocument();
  });

  it("likes the clip and keeps the server's count", async () => {
    setClipLike.mockResolvedValue({ clip_id: "c1", liked: true, like_count: 5 });
    const user = userEvent.setup();
    renderCard();

    await user.click(screen.getByTestId("clip-like-button"));

    expect(setClipLike).toHaveBeenCalledWith("c1", true);
    await waitFor(() =>
      expect(screen.getByTestId("clip-like-button")).toHaveAttribute("aria-pressed", "true"),
    );
    expect(screen.getByTestId("clip-like-count")).toHaveTextContent("5 likes");
    expect(screen.getByTestId("clip-like-button")).toHaveAccessibleName("Remove like");
  });

  it("remembers the like after a reload, even when the cached feed still says 4", async () => {
    setClipLike.mockResolvedValue({ clip_id: "c1", liked: true, like_count: 5 });
    const user = userEvent.setup();
    renderCard();
    await user.click(screen.getByTestId("clip-like-button"));
    await waitFor(() =>
      expect(screen.getByTestId("clip-like-button")).toHaveAttribute("aria-pressed", "true"),
    );
    cleanup();

    renderCard();

    await waitFor(() =>
      expect(screen.getByTestId("clip-like-button")).toHaveAttribute("aria-pressed", "true"),
    );
    expect(screen.getByTestId("clip-like-count")).toHaveTextContent("5 likes");
  });

  it("forgets a like that was removed", async () => {
    setClipLike
      .mockResolvedValueOnce({ clip_id: "c1", liked: true, like_count: 5 })
      .mockResolvedValueOnce({ clip_id: "c1", liked: false, like_count: 4 });
    const user = userEvent.setup();
    renderCard();
    await user.click(screen.getByTestId("clip-like-button"));
    await waitFor(() =>
      expect(screen.getByTestId("clip-like-button")).toHaveAttribute("aria-pressed", "true"),
    );
    await user.click(screen.getByTestId("clip-like-button"));
    await waitFor(() =>
      expect(screen.getByTestId("clip-like-button")).toHaveAttribute("aria-pressed", "false"),
    );
    cleanup();

    renderCard();

    expect(screen.getByTestId("clip-like-button")).toHaveAttribute("aria-pressed", "false");
    expect(screen.getByTestId("clip-like-count")).toHaveTextContent("4 likes");
  });

  it("goes back to the old state when the like fails", async () => {
    setClipLike.mockResolvedValue(null);
    const user = userEvent.setup();
    renderCard();

    await user.click(screen.getByTestId("clip-like-button"));

    await waitFor(() =>
      expect(screen.getByTestId("clip-like-button")).toHaveAttribute("aria-pressed", "false"),
    );
    expect(screen.getByTestId("clip-like-count")).toHaveTextContent("4 likes");
  });

  it("sends a signed-out shopper to sign in and back", async () => {
    setClipLike.mockResolvedValue("signed_out");
    const user = userEvent.setup();
    renderCard();

    await user.click(screen.getByTestId("clip-like-button"));

    await waitFor(() =>
      expect(push).toHaveBeenCalledWith(expect.stringMatching(/^\/en\/login\?next=/)),
    );
    expect(screen.getByTestId("clip-like-count")).toHaveTextContent("4 likes");
  });
});
