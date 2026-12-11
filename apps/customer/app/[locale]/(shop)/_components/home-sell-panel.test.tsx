// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { MONO_DARK, MONO_LIGHT } from "@vergeo/ui/src/accent-palette";
import { contrastRatio } from "@vergeo/ui/src/brand-theme";
import { cleanup, render, screen } from "@testing-library/react";
import { createTranslator, NextIntlClientProvider } from "next-intl";
import { afterEach, describe, expect, it } from "vitest";

import catalogMessages from "../../../../../../packages/i18n/messages/en/catalog.json";

import { HOME_SELL_PANEL_CTA_CLASSES, HomeSellCta } from "./home-sell-panel";

const t = createTranslator({
  locale: "en",
  messages: { catalog: catalogMessages },
  namespace: "catalog",
});

afterEach(() => {
  cleanup();
});

function panelPalette(theme: "light" | "dark") {
  const palette = theme === "light" ? MONO_LIGHT : MONO_DARK;
  return {
    panelBg: palette.panel,
    panelText: palette.panelText,
    panelMuted: palette.panelMuted,
  };
}

describe("HomeSellCta", () => {
  it("links to the sell page", () => {
    render(
      <NextIntlClientProvider locale="en" messages={{ catalog: catalogMessages }}>
        <HomeSellCta locale="en" t={t} />
      </NextIntlClientProvider>,
    );
    expect(screen.getByRole("link", { name: "See how selling works" })).toHaveAttribute(
      "href",
      "/en/sell",
    );
    const link = screen.getByRole("link", { name: "See how selling works" });
    expect(link.className).toContain("bg-panel-text");
    expect(link.className).toContain("text-panel");
  });

  it("meets contrast on mono panel backgrounds (light and dark)", () => {
    for (const theme of ["light", "dark"] as const) {
      const { panelBg, panelText } = panelPalette(theme);
      const ctaTextRatio = contrastRatio(panelBg, panelText);
      const borderRatio = contrastRatio(panelText, panelBg);
      expect(ctaTextRatio).toBeGreaterThanOrEqual(4.5);
      expect(borderRatio).toBeGreaterThanOrEqual(3);
    }
    expect(HOME_SELL_PANEL_CTA_CLASSES).toContain("border-panel-text/80");
  });
});
