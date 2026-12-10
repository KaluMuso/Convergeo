import { existsSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import {
  auditRouteSet,
  collectRouteSizes,
  evaluateRoutes,
  loadBudgetConfig,
  routeToLabel,
} from "../../../../../../scripts/ci/bundle-guard.mjs";

const CHECKOUT_ROUTE = "/[locale]/(shop)/checkout/page";
const MANIFEST = join(process.cwd(), ".next/app-build-manifest.json");

describe("checkout route JS budget", () => {
  it("stays within the audited 150 KB gz ceiling when a production build exists", () => {
    if (!existsSync(MANIFEST)) {
      return;
    }

    const config = loadBudgetConfig();
    const sizes = collectRouteSizes(MANIFEST, join(process.cwd(), ".next"));
    const sizeKb = sizes[CHECKOUT_ROUTE];
    if (sizeKb === undefined) {
      throw new Error(`Missing route size for ${CHECKOUT_ROUTE}`);
    }

    const violations = evaluateRoutes({ [CHECKOUT_ROUTE]: sizeKb }, config, {
      [CHECKOUT_ROUTE]: sizeKb,
    });
    expect(violations).toEqual([]);
    expect(auditRouteSet(config).has(CHECKOUT_ROUTE)).toBe(true);
    expect(routeToLabel(CHECKOUT_ROUTE)).toBe("/{locale}/checkout");
    expect(sizeKb).toBeLessThanOrEqual(config.defaultMaxKbGz);
  });
});
