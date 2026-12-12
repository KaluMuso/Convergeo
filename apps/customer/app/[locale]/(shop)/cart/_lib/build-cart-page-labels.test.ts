import { clearMessageCache } from "@vergeo/i18n";
import { describe, expect, it, beforeEach } from "vitest";

import { buildCartPageLabels, resolveCartShellCopy } from "./build-cart-page-labels";

const LOCALES = ["en", "fr", "zh", "bem", "nya"] as const;
const NAMESPACE = "checkout";

type StringLeaf = { relativePath: string; value: string };

function collectStringLeaves(
  value: unknown,
  relativePath: string,
  out: StringLeaf[] = [],
): StringLeaf[] {
  if (typeof value === "string") {
    out.push({ relativePath, value });
    return out;
  }
  if (Array.isArray(value)) {
    value.forEach((item, index) =>
      collectStringLeaves(item, relativePath ? `${relativePath}.${index}` : String(index), out),
    );
    return out;
  }
  if (value !== null && typeof value === "object") {
    for (const [key, nested] of Object.entries(value)) {
      const next = relativePath ? `${relativePath}.${key}` : key;
      collectStringLeaves(nested, next, out);
    }
  }
  return out;
}

function assertNotRawKeyPath(relativePath: string, rendered: string): void {
  expect(rendered, relativePath).not.toBe(relativePath);
  expect(rendered, relativePath).not.toBe(`${NAMESPACE}.${relativePath}`);
}

describe("cart page labels — no raw i18n key paths", () => {
  beforeEach(() => {
    clearMessageCache();
  });

  it.each(LOCALES)(
    "%s: resolveCartShellCopy (empty-cart shell) resolves trust copy",
    async (locale) => {
      const { title, loading, trust } = await resolveCartShellCopy(locale);
      assertNotRawKeyPath("cart.title", title);
      assertNotRawKeyPath("cart.loading", loading);
      assertNotRawKeyPath("cart.escrowExplainer", trust);
      expect(trust).not.toBe("checkout.payment.escrowExplainer");
      expect(trust).not.toBe("payment.escrowExplainer");
    },
  );

  it.each(LOCALES)(
    "%s: buildCartPageLabels (empty + populated label bundle) has no raw key leaks",
    async (locale) => {
      const labels = await buildCartPageLabels(locale);
      const leaves = collectStringLeaves(labels, "", []);
      expect(leaves.length).toBeGreaterThan(0);
      for (const { relativePath, value } of leaves) {
        assertNotRawKeyPath(relativePath, value);
      }
    },
  );
});
