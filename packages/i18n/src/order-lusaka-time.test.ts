import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

const repoRoot = join(fileURLToPath(new URL("../../..", import.meta.url)));

/** Order surfaces that must use @vergeo/i18n Lusaka formatters, not bare locale date APIs. */
export const ORDER_LUSAKA_TIME_SURFACES = [
  "apps/customer/app/[locale]/account/orders/_components/order-timeline.tsx",
  "apps/customer/app/[locale]/account/orders/[id]/_components/dispatch-timeline.tsx",
  "apps/customer/app/[locale]/account/orders/[id]/_components/courier-delivery.tsx",
  "apps/customer/app/[locale]/account/orders/page.tsx",
  "apps/vendor/app/[locale]/orders/_components/courier-status.tsx",
  "apps/vendor/app/[locale]/orders/_components/order-guidance.tsx",
  "apps/admin/app/[locale]/orders/_components/OrderTimeline.tsx",
  "apps/admin/app/[locale]/orders/_components/OrderSearch.tsx",
  "apps/admin/app/[locale]/support/_components/ContextCard.tsx",
  "apps/admin/app/[locale]/disputes/_components/ContextPanel.tsx",
  "apps/admin/app/[locale]/disputes/_components/DisputeQueue.tsx",
  "apps/admin/app/[locale]/disputes/_components/EvidenceViewer.tsx",
  "apps/admin/app/[locale]/support/_components/InteractionLog.tsx",
  "apps/admin/app/[locale]/orders/_components/CodPhoneConfirmPanel.tsx",
  "apps/admin/app/[locale]/orders/_components/CodPhoneCallActions.tsx",
  "apps/vendor/app/[locale]/disputes/_components/disputes-list.tsx",
] as const;

const BARE_LOCALE_DATE_RE = /\.toLocale(?:Date|Time)?String\b/;
const BARE_INTL_DT_RE = /new\s+Intl\.DateTimeFormat\s*\(/;

describe("order Lusaka time guard", () => {
  it("order timeline surfaces do not call bare toLocale* or Intl.DateTimeFormat", () => {
    const offenders: string[] = [];
    for (const rel of ORDER_LUSAKA_TIME_SURFACES) {
      const source = readFileSync(join(repoRoot, rel), "utf8");
      if (BARE_LOCALE_DATE_RE.test(source) || BARE_INTL_DT_RE.test(source)) {
        offenders.push(rel);
      }
    }
    expect(offenders).toEqual([]);
  });
});
