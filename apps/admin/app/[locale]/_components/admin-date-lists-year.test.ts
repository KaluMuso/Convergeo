import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { formatLusakaDateTimeWithYear } from "@vergeo/i18n";
import { describe, expect, it } from "vitest";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");

const LIST_SURFACES = [
  "kyc/_components/DecisionPanel.tsx",
  "orders/_components/OrderSearch.tsx",
  "disputes/_components/DisputeQueue.tsx",
  "support/_components/InteractionLog.tsx",
  "support/whatsapp-outbox/_components/WhatsAppOutboxBoard.tsx",
  "offers/_components/OffersBoard.tsx",
  "merch/_components/MerchBoard.tsx",
] as const;

describe("admin list timestamps show the year", () => {
  it("formatLusakaDateTimeWithYear includes a four-digit year", () => {
    const label = formatLusakaDateTimeWithYear(new Date("2026-06-15T10:00:00.000Z"), "en");
    expect(label).toMatch(/\b2026\b/);
  });

  it("target list surfaces use formatLusakaDateTimeWithYear, not the shorter formatter", () => {
    const missing: string[] = [];
    for (const rel of LIST_SURFACES) {
      const source = readFileSync(join(root, rel), "utf8");
      if (!source.includes("formatLusakaDateTimeWithYear")) {
        missing.push(rel);
      }
      if (/formatLusakaDateTime[^W]/.test(source)) {
        missing.push(`${rel} (still uses formatLusakaDateTime)`);
      }
    }
    expect(missing).toEqual([]);
  });
});
