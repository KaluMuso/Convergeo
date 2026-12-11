// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";

import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { NextIntlClientProvider, useTranslations } from "next-intl";
import { afterEach, describe, expect, it } from "vitest";

import { loadNamespace } from "@vergeo/i18n";
import checkoutMessages from "../../../packages/i18n/messages/en/checkout.json";
import { createTranslator, type AbstractIntlMessages } from "next-intl";
import CheckoutMessagesBoundary from "../app/[locale]/_components/checkout-messages-boundary";
import { ExtraMessages } from "../app/[locale]/_components/scoped-messages";

const APP = join(__dirname, "..", "app", "[locale]");

function walk(dir: string, out: string[] = []): string[] {
  for (const entry of readdirSync(dir)) {
    const full = join(dir, entry);
    if (statSync(full).isDirectory()) walk(full, out);
    else if (/\.tsx?$/.test(entry) && !/\.test\.tsx?$/.test(entry)) out.push(full);
  }
  return out;
}

const rel = (file: string) => relative(APP, file).replaceAll("\\", "/");
const read = (path: string) => readFileSync(join(APP, path), "utf8");

// The shop and root client providers no longer carry `checkout`; only these subtrees
// get it (cart/checkout layouts, and the lazily-mounted mini-cart host).
const CHECKOUT_ZONES = ["(shop)/_components/cart/", "(shop)/cart/", "(shop)/checkout/"];

describe("checkout namespace scoping", () => {
  it("only cart/checkout code reads useTranslations('checkout…') on the client", () => {
    const offenders = walk(APP)
      .filter((file) => /useTranslations\(\s*["']checkout[."']/.test(readFileSync(file, "utf8")))
      .map(rel)
      .filter((path) => !CHECKOUT_ZONES.some((zone) => path.startsWith(zone)));
    // A new caller elsewhere would render raw key paths: give its route the namespace
    // (ExtraMessages in a layout) and extend CHECKOUT_ZONES.
    expect(offenders).toEqual([]);
  });

  it("cart and checkout routes supply the namespace in their own layout", () => {
    for (const path of ["(shop)/cart/layout.tsx", "(shop)/checkout/layout.tsx"]) {
      const source = read(path);
      expect(source, path).toContain('loadNamespace(locale as Locale, "checkout")');
      expect(source, path).toContain("ExtraMessages");
    }
  });

  it("the shop layout no longer ships checkout and mounts the cart host lazily", () => {
    const source = read("(shop)/layout.tsx");
    expect(source).not.toMatch(/loadNamespace\([^)]*"checkout"\)/);
    expect(source).toContain("<LazyCheckoutMessages");
    expect(source).toContain("<LazyCartHostSlotOnOtherRoutes");
  });

  it("the root layout does not load the checkout namespace", () => {
    const source = read("layout.tsx");
    expect(source).toContain("clientNamespaces as AbstractIntlMessages");
    expect(source).not.toMatch(/loadNamespace\([^)]*"checkout"\)/);
    expect(source).not.toMatch(/NextIntlClientProvider messages=\{messages\}/);
  });

  it("shop and account layouts supply merge-recovery labels without client checkout", () => {
    for (const path of ["(shop)/layout.tsx", "account/layout.tsx", "(auth)/layout.tsx"]) {
      const source = read(path);
      expect(source, path).toContain("CustomerAuthBarrier");
      expect(source, path).toContain("loadMergeRecoveryLabels");
    }
  });
});

describe("cart and checkout route strings", () => {
  it("resolves cart copy and surfaces a missing key as the raw path", async () => {
    const checkout = await loadNamespace("en", "checkout");
    const t = createTranslator({
      locale: "en",
      messages: { checkout } as AbstractIntlMessages,
      namespace: "checkout",
    });
    expect(t("cart.viewCart")).toBe(
      (checkoutMessages as { cart: { viewCart: string } }).cart.viewCart,
    );
    const broken = { ...(checkout as Record<string, unknown>) };
    const cart = { ...(broken.cart as Record<string, unknown>) };
    delete cart.viewCart;
    broken.cart = cart;
    const tBroken = createTranslator({
      locale: "en",
      messages: { checkout: broken } as AbstractIntlMessages,
      namespace: "checkout",
    });
    expect(tBroken("cart.viewCart")).toBe("checkout.cart.viewCart");
  });
});

function CartTitle() {
  const t = useTranslations("checkout.cart");
  return <p data-testid="probe">{t("viewCart")}</p>;
}

afterEach(cleanup);

describe("runtime key resolution", () => {
  const expected = (checkoutMessages as { cart: { viewCart: string } }).cart.viewCart;

  it("ExtraMessages resolves checkout keys without the parent carrying them", () => {
    render(
      <NextIntlClientProvider locale="en" messages={{ common: {} }}>
        <ExtraMessages extra={{ checkout: checkoutMessages }}>
          <CartTitle />
        </ExtraMessages>
      </NextIntlClientProvider>,
    );
    expect(screen.getByTestId("probe")).toHaveTextContent(expected);
  });

  it("the lazy boundary renders children only once real checkout copy has loaded", async () => {
    render(
      <NextIntlClientProvider locale="en" messages={{ common: {} }}>
        <CheckoutMessagesBoundary locale="en">
          <CartTitle />
        </CheckoutMessagesBoundary>
      </NextIntlClientProvider>,
    );
    expect(screen.queryByTestId("probe")).toBeNull();
    await waitFor(() => expect(screen.getByTestId("probe")).toHaveTextContent(expected));
    expect(screen.getByTestId("probe")).not.toHaveTextContent("checkout.cart.viewCart");
  });
});
