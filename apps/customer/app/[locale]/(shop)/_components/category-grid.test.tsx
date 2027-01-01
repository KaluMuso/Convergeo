// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { createTranslator } from "next-intl";
import { afterEach, describe, expect, it, vi } from "vitest";

import catalogMessages from "../../../../../../packages/i18n/messages/en/catalog.json";

import { CategoryGrid, readCategoryImageMap } from "./category-grid";

vi.mock("@vergeo/ui/src/media/cloudinary-image-static", () => ({
  CloudinaryImageStatic: ({ publicId }: { publicId: string }) => (
    <img alt="" data-testid="cloudinary-image" data-public-id={publicId} />
  ),
}));

afterEach(() => {
  cleanup();
});

const t = createTranslator({
  locale: "en",
  messages: { catalog: catalogMessages },
  namespace: "catalog",
}) as unknown as (key: string, values?: Record<string, string | number>) => string;

vi.mock("next/link", async (importOriginal) => ({
  ...(await importOriginal<typeof import("next/link")>()),
  useLinkStatus: () => ({ pending: true }),
}));

describe("readCategoryImageMap", () => {
  it("reads slug→publicId maps from merch payload", () => {
    const map = readCategoryImageMap({
      images: { electronics: "campaign/electronics-tile" },
      category_images: [{ slug: "fashion", image_public_id: "campaign/fashion-tile" }],
    });
    expect(map.get("electronics")).toBe("campaign/electronics-tile");
    expect(map.get("fashion")).toBe("campaign/fashion-tile");
  });
});

describe("CategoryGrid (CUST-HOME-01)", () => {
  it("falls back to default department photography when merch sets no image", () => {
    render(
      <CategoryGrid
        categories={[
          {
            id: "1",
            name: "Electronics",
            slug: "electronics",
            path: "electronics",
            position: 0,
            parent_id: null,
            prohibited: false,
          },
        ]}
        locale="en"
        t={t}
      />,
    );
    expect(screen.getByTestId("category-image")).toBeInTheDocument();
    expect(screen.queryByTestId("category-fallback-icon")).not.toBeInTheDocument();
  });

  it("hides categories marked empty (has_listings false)", () => {
    render(
      <CategoryGrid
        categories={[
          {
            id: "1",
            name: "Electronics",
            slug: "electronics",
            path: "electronics",
            position: 0,
            parent_id: null,
            prohibited: false,
            has_listings: true,
          },
          {
            id: "2",
            name: "Fashion",
            slug: "fashion",
            path: "fashion",
            position: 1,
            parent_id: null,
            prohibited: false,
            has_listings: false,
          },
        ]}
        locale="en"
        t={t}
      />,
    );
    expect(screen.getByTestId("home-category-electronics")).toBeInTheDocument();
    expect(screen.queryByTestId("home-category-fashion")).not.toBeInTheDocument();
  });

  it("renders accessible links with colour/icon fallback when no image is configured", () => {
    render(
      <CategoryGrid
        categories={[
          {
            id: "1",
            name: "Electronics",
            slug: "electronics-unmapped",
            path: "electronics",
            position: 0,
            parent_id: null,
            prohibited: false,
          },
        ]}
        locale="en"
        t={t}
      />,
    );

    const link = screen.getByRole("link", { name: "Browse Electronics" });
    expect(link.querySelector("[data-link-pending]")).not.toBeNull();
    expect(screen.getByTestId("card-link-pending")).toBeVisible();
    expect(screen.getByTestId("home-category-electronics-unmapped")).toHaveAttribute(
      "href",
      "/en/c/electronics-unmapped",
    );
    expect(screen.getByTestId("category-fallback-icon")).toBeInTheDocument();
    expect(screen.queryByTestId("category-image")).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Browse Electronics" })).toBeInTheDocument();
  });

  it("allows two-line category labels without clipping", () => {
    render(
      <CategoryGrid
        categories={[
          {
            id: "1",
            name: "Personal Care & Beauty",
            slug: "personal-care",
            path: "personal-care",
            position: 0,
            parent_id: null,
            prohibited: false,
          },
        ]}
        locale="en"
        t={t}
      />,
    );
    const label = screen.getByText("Personal Care & Beauty");
    expect(label).toHaveClass("line-clamp-2", "leading-snug", "min-h-10");
  });

  it("uses a denser marketplace category grid on desktop", () => {
    render(
      <CategoryGrid
        categories={[
          {
            id: "1",
            name: "Electronics",
            slug: "electronics",
            path: "electronics",
            position: 0,
            parent_id: null,
            prohibited: false,
          },
        ]}
        locale="en"
        t={t}
      />,
    );
    const grid = screen.getByTestId("home-category-grid");
    expect(grid).toHaveClass("md:grid-cols-6", "lg:grid-cols-8", "xl:grid-cols-10");
  });

  it("uses an approved merch image when provided", () => {
    render(
      <CategoryGrid
        slot={{
          id: "cat-grid",
          slot_key: "category_grid",
          variant_key: "default",
          payload: { images: { electronics: "campaign/electronics-tile" } },
          schedule_from: null,
          schedule_to: null,
          position: 0,
          active: true,
        }}
        categories={[
          {
            id: "1",
            name: "Electronics",
            slug: "electronics",
            path: "electronics",
            position: 0,
            parent_id: null,
            prohibited: false,
          },
        ]}
        locale="en"
        t={t}
      />,
    );

    expect(screen.getByTestId("category-image")).toBeInTheDocument();
    expect(screen.getByTestId("cloudinary-image")).toHaveAttribute(
      "data-public-id",
      "campaign/electronics-tile",
    );
  });

  it("uses the admin-set icon over the built-in photo, but campaign art still wins", () => {
    const category = {
      id: "1",
      name: "Electronics",
      slug: "electronics",
      path: "electronics",
      position: 0,
      parent_id: null,
      prohibited: false,
      icon_public_id: "categories/icons/electronics",
    };
    const { unmount } = render(<CategoryGrid categories={[category]} locale="en" t={t} />);
    expect(screen.getByTestId("cloudinary-image")).toHaveAttribute(
      "data-public-id",
      "categories/icons/electronics",
    );
    unmount();

    render(
      <CategoryGrid
        slot={{
          id: "cat-grid",
          slot_key: "category_grid",
          variant_key: "default",
          payload: { images: { electronics: "campaign/electronics-tile" } },
          schedule_from: null,
          schedule_to: null,
          position: 0,
          active: true,
        }}
        categories={[category]}
        locale="en"
        t={t}
      />,
    );
    expect(screen.getByTestId("cloudinary-image")).toHaveAttribute(
      "data-public-id",
      "campaign/electronics-tile",
    );
  });
});
