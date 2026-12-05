// @vitest-environment jsdom
import { NextIntlClientProvider } from "next-intl";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import { CategoryConfigTabs } from "./CategoryConfigTabs";

vi.mock("./CategoryTreeEditor", () => ({
  CategoryTreeEditor: () => <div data-testid="product-tree">product</div>,
}));

vi.mock("./TaxonomySlugTreeEditor", () => ({
  TaxonomySlugTreeEditor: ({ umbrella }: { umbrella: string }) => (
    <div data-testid={`${umbrella}-tree`}>{umbrella}</div>
  ),
}));

const messages = {
  config: {
    categories: {
      umbrellaTabsLabel: "Catalog taxonomy",
      umbrellaTabs: {
        product: "Product categories",
        service: "Service categories",
        event: "Event categories",
      },
    },
  },
};

describe("CategoryConfigTabs", () => {
  it("renders product, service and event tab labels", () => {
    const html = renderToStaticMarkup(
      <NextIntlClientProvider locale="en" messages={{ admin: messages }} timeZone="UTC">
        <CategoryConfigTabs />
      </NextIntlClientProvider>,
    );
    expect(html).toContain("Product categories");
    expect(html).toContain("Service categories");
    expect(html).toContain("Event categories");
    expect(html).toContain('data-testid="product-tree"');
  });
});
