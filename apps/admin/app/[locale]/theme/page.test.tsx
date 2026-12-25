import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("@vergeo/i18n", () => ({
  LOCALES: ["en", "bem", "nya", "fr", "zh"],
}));

vi.mock("next-intl/server", () => ({
  setRequestLocale: vi.fn(),
}));

vi.mock("../../../lib/admin-page-metadata", () => ({
  adminNavPageMetadata: vi.fn().mockResolvedValue({}),
}));

vi.mock("../../../lib/admin-translator", () => ({
  getAdminTranslator: vi.fn(async () => (key: string) => key),
}));

import ThemePresetsPage from "./page";

describe("theme presets page", () => {
  it("renders active card and tap-sized sample controls", async () => {
    const html = renderToStaticMarkup(
      await ThemePresetsPage({ params: Promise.resolve({ locale: "en" }) }),
    );
    expect(html).toContain('data-testid="admin-theme-console"');
    expect(html).toContain('data-testid="admin-theme-active"');
    expect(html).toContain("min-h-11");
    expect(html).not.toContain("min-h-9");
  });
});
