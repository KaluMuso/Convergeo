import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

import { formatLusakaDate, formatLusakaDateTime } from "./format/datetime";

const repoRoot = join(fileURLToPath(new URL("../../..", import.meta.url)));

/** Admin UI files that render an instant or calendar date to operators. */
export const ADMIN_LUSAKA_DISPLAY_SURFACES = [
  "apps/admin/app/[locale]/_components/DashboardBoard.tsx",
  "apps/admin/app/[locale]/_components/ReconciliationTile.tsx",
  "apps/admin/app/[locale]/advertising/_components/AdvertisingBoard.tsx",
  "apps/admin/app/[locale]/ask-audit/_components/AskAuditBoard.tsx",
  "apps/admin/app/[locale]/audit-log/audit-log-board.tsx",
  "apps/admin/app/[locale]/business/_components/BusinessQueue.tsx",
  "apps/admin/app/[locale]/config/_components/VendorPlansEditor.tsx",
  "apps/admin/app/[locale]/disputes/_components/ContextPanel.tsx",
  "apps/admin/app/[locale]/disputes/_components/DisputeQueue.tsx",
  "apps/admin/app/[locale]/disputes/_components/EvidenceViewer.tsx",
  "apps/admin/app/[locale]/events/_components/AdvanceDebts.tsx",
  "apps/admin/app/[locale]/home-feed/_components/HomeFeedBoard.tsx",
  "apps/admin/app/[locale]/intake/_components/IntakeQueue.tsx",
  "apps/admin/app/[locale]/kyc/_components/DecisionPanel.tsx",
  "apps/admin/app/[locale]/kyc/_components/KycQueue.tsx",
  "apps/admin/app/[locale]/made-in-zambia/_components/MadeInZambiaQueue.tsx",
  "apps/admin/app/[locale]/merch/_components/MerchBoard.tsx",
  "apps/admin/app/[locale]/moderation/flags/_components/FlagQueue.tsx",
  "apps/admin/app/[locale]/moderation/products/_components/PendingCanonicalQueue.tsx",
  "apps/admin/app/[locale]/offers/_components/OffersBoard.tsx",
  "apps/admin/app/[locale]/orders/_components/CodConfirmCallsPanel.tsx",
  "apps/admin/app/[locale]/orders/_components/CodPhoneCallActions.tsx",
  "apps/admin/app/[locale]/orders/_components/CodPhoneConfirmPanel.tsx",
  "apps/admin/app/[locale]/orders/_components/OrderSearch.tsx",
  "apps/admin/app/[locale]/orders/_components/OrderTimeline.tsx",
  "apps/admin/app/[locale]/orders/cod-handover/_components/CodHandoverBoard.tsx",
  "apps/admin/app/[locale]/orders/refunds-owed/_components/RefundsOwedBoard.tsx",
  "apps/admin/app/[locale]/orders/returns/_components/ReturnsBoard.tsx",
  "apps/admin/app/[locale]/orders/today/_components/OrdersTodayBoard.tsx",
  "apps/admin/app/[locale]/services/open-requests/_components/OpenRequestsBoard.tsx",
  "apps/admin/app/[locale]/support/_components/ContextCard.tsx",
  "apps/admin/app/[locale]/support/_components/InteractionLog.tsx",
  "apps/admin/app/[locale]/support/whatsapp-outbox/_components/WhatsAppOutboxBoard.tsx",
  "apps/admin/app/[locale]/support/whatsapp-shops/_components/WhatsAppShops.tsx",
  "apps/admin/app/[locale]/trials/_components/TrialsBoard.tsx",
] as const;

const BARE_LOCALE_DATE_RE = /\.toLocale(?:Date|Time)?String\b/;
const BARE_FORMATTER_DATE_RE = /format\.dateTime\s*\(/;
const BARE_INTL_DT_RE = /new\s+Intl\.DateTimeFormat\s*\(/;

describe("admin Lusaka time guard", () => {
  it("admin display surfaces do not call bare toLocale*, next-intl dateTime, or Intl.DateTimeFormat", () => {
    const offenders: string[] = [];
    for (const rel of ADMIN_LUSAKA_DISPLAY_SURFACES) {
      const source = readFileSync(join(repoRoot, rel), "utf8");
      if (
        BARE_LOCALE_DATE_RE.test(source) ||
        BARE_FORMATTER_DATE_RE.test(source) ||
        BARE_INTL_DT_RE.test(source)
      ) {
        offenders.push(rel);
      }
    }
    expect(offenders).toEqual([]);
  });

  it("shows the next Lusaka calendar day for a UTC instant just before midnight", () => {
    const utcBeforeMidnight = new Date("2026-12-11T23:30:00.000Z");
    expect(formatLusakaDateTime(utcBeforeMidnight, "en")).toBe("Sat, 12 Dec, 01:30");
    expect(formatLusakaDate(utcBeforeMidnight, "en")).toBe("12 Dec 2026");
  });
});
