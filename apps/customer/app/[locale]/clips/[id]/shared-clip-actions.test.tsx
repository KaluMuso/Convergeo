// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, describe, expect, it, vi } from "vitest";

import clipsMessages from "../../../../../../packages/i18n/messages/en/clips.json";

import { SharedClipActions } from "./shared-clip-actions";

import type { Clip } from "../_components/types";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));
vi.mock("../../../../lib/engagement-api", () => ({
  hasCustomerSession: vi.fn().mockResolvedValue(false),
  isFollowingVendor: vi.fn().mockResolvedValue(null),
  setVendorFollow: vi.fn().mockResolvedValue(false),
  setClipLike: vi.fn().mockResolvedValue("signed_out"),
}));

const CLIP: Clip = {
  id: "c1",
  caption: null,
  poster_url: null,
  duration_s: 20,
  renditions: {},
  like_count: 3,
  comment_count: 0,
  view_count: 0,
  published_at: null,
  vendor: { vendor_id: "v1", display_name: "Alpha Traders", slug: "alpha" },
  listings: [],
};

afterEach(cleanup);

describe("shared clip page actions", () => {
  it("shows the like heart, the shop link and Follow", () => {
    render(
      <NextIntlClientProvider locale="en" messages={{ clips: clipsMessages }} onError={() => {}}>
        <SharedClipActions clip={CLIP} locale="en" />
      </NextIntlClientProvider>,
    );

    expect(screen.getByTestId("clip-like-count")).toHaveTextContent("3 likes");
    expect(screen.getByText("Visit Alpha Traders")).toHaveAttribute("href", "/en/v/alpha");
    expect(screen.getByTestId("vendor-follow")).toBeInTheDocument();
  });
});
