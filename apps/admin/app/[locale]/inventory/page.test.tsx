import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("../_components/oversight-list", () => ({
  OversightList: () => <div data-testid="oversight-list-stub" />,
}));

import InventoryPage from "./page";

describe("inventory page shell", () => {
  it("wraps the oversight list with overflow guard for 360px", () => {
    const html = renderToStaticMarkup(<InventoryPage />);
    expect(html).toContain('data-testid="admin-inventory-page"');
    expect(html).toContain("overflow-x-hidden");
    expect(html).toContain("min-w-0");
  });
});
