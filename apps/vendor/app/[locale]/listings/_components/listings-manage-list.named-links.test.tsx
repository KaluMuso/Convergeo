// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ListingsManageList } from "./listings-manage-list";

const mocks = vi.hoisted(() => ({
  session: { access_token: "token" },
  listings: [
    {
      id: "list-za-710",
      title: "Copper pipe elbow",
      price_ngwee: 18000,
      compare_at_ngwee: null,
      condition: "new",
      stock_mode: "tracked",
      stock_qty: 6,
      status: "active",
      product_id: "prod-710",
      wholesale: false,
      images: [{ id: "img", cloudinary_public_id: "listings/pipe", position: 1 }],
    },
  ],
}));

vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams(),
}));

vi.mock("next-intl", () => ({
  useTranslations: () => (key: string) => key,
}));

vi.mock("@vergeo/auth/use-session", () => ({
  useSession: () => ({ session: mocks.session, loading: false }),
}));

vi.mock("../[id]/edit/_lib/manage-client", () => ({
  createManageClient: () => ({
    listListings: vi.fn(async () => mocks.listings),
  }),
}));

vi.mock("./plan-usage-card", () => ({ PlanUsageCard: () => null }));
vi.mock("./listing-guide", () => ({
  ListingStatusGuide: () => null,
  ListingTipsPanel: () => null,
  ListingVisibilityHint: () => null,
}));

vi.mock("@vergeo/ui/src/media/cloudinary-image", () => ({
  CloudinaryImage: () => <img alt="" data-testid="listing-cover" />,
}));

afterEach(() => {
  cleanup();
});

describe("ListingsManageList named action links", () => {
  it("names Edit and stock links after the listing title", async () => {
    render(<ListingsManageList locale="en" />);
    const edit = await screen.findByRole("link", {
      name: "listings.manage.editCta: Copper pipe elbow",
    });
    expect(edit).toHaveAttribute("href", "/en/listings/list-za-710/edit");
    const stock = screen.getByRole("link", {
      name: "listings.manage.stock.heading: Copper pipe elbow",
    });
    expect(stock).toHaveAttribute("href", "/en/listings/list-za-710/edit#stock");
  });
});
