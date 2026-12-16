// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen, within } from "@testing-library/react";
import { createTranslator } from "next-intl";
import { afterEach, describe, expect, it } from "vitest";

import bemCatalog from "../../../../../../packages/i18n/messages/bem/catalog.json";
import catalogMessages from "../../../../../../packages/i18n/messages/en/catalog.json";
import frCatalog from "../../../../../../packages/i18n/messages/fr/catalog.json";
import nyaCatalog from "../../../../../../packages/i18n/messages/nya/catalog.json";
import zhCatalog from "../../../../../../packages/i18n/messages/zh/catalog.json";

import { HomeTrustStrip } from "./home-trust-strip";

afterEach(() => {
  cleanup();
});

function labelsFrom(messages: typeof catalogMessages) {
  const t = createTranslator({
    locale: "en",
    messages: { catalog: messages },
    namespace: "catalog",
  });
  return {
    ariaLabel: t("home.trustStrip.ariaLabel"),
    escrow: t("home.trustStrip.escrow"),
    verified: t("home.trustStrip.verified"),
    lusaka: t("home.trustStrip.lusaka"),
    returns: t("home.trustStrip.returns"),
  };
}

/** Payments are live: the strip may mention Mobile Money, never the "MoMo" shorthand. */
const BANNED_SHORTHAND = /\bmomo\b/i;

describe("HomeTrustStrip", () => {
  it("renders the four trust items in order", () => {
    render(<HomeTrustStrip labels={labelsFrom(catalogMessages)} />);
    const strip = screen.getByTestId("home-trust-strip");
    expect(strip).toHaveAttribute("aria-label", "Why shop on Convergeo");
    const items = within(strip).getAllByRole("listitem");
    expect(items.map((item) => item.textContent)).toEqual([
      catalogMessages.home.trustStrip.escrow,
      catalogMessages.home.trustStrip.verified,
      catalogMessages.home.trustStrip.lusaka,
      catalogMessages.home.trustStrip.returns,
    ]);
  });

  it("keeps decorative glyphs out of the accessibility tree", () => {
    const { container } = render(<HomeTrustStrip labels={labelsFrom(catalogMessages)} />);
    for (const svg of container.querySelectorAll("svg")) {
      expect(svg).toHaveAttribute("aria-hidden", "true");
    }
  });

  it("ships en/fr/zh strings and flags bem/nya as untranslated placeholders", () => {
    for (const messages of [catalogMessages, frCatalog, zhCatalog]) {
      const strip = messages.home.trustStrip;
      expect(Object.values(strip).every((value) => value.length > 0)).toBe(true);
      expect(Object.values(strip).join(" ")).not.toMatch(BANNED_SHORTHAND);
      expect(strip.escrow).not.toMatch(/^⚠/);
    }
    expect(frCatalog.home.trustStrip.escrow).not.toBe(catalogMessages.home.trustStrip.escrow);
    expect(zhCatalog.home.trustStrip.escrow).not.toBe(catalogMessages.home.trustStrip.escrow);
    for (const messages of [bemCatalog, nyaCatalog]) {
      expect(messages.home.trustStrip.escrow).toBe(`⚠ ${catalogMessages.home.trustStrip.escrow}`);
    }
  });

  it("keeps en/fr/zh trust + sell copy free of claims that are not live yet (payouts)", () => {
    const claims = /mobile-money payouts|start selling today/i;
    for (const messages of [catalogMessages, frCatalog, zhCatalog]) {
      const blob = [
        messages.home.hero.escrowLine,
        messages.home.hero.fallbackSubtitle,
        // fr/zh drop the changed sell keys so English shows until they are translated.
        (messages.home.sellCta as { body?: string }).body ?? "",
        (messages.home.sellCta as { cta?: string }).cta ?? "",
      ].join(" ");
      expect(blob).not.toMatch(claims);
    }
  });
});
