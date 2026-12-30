import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");

const LAYOUT_SURFACES = [
  "orders/_components/OrderSearch.tsx",
  "disputes/_components/DisputeQueue.tsx",
  "support/_components/InteractionLog.tsx",
  "support/whatsapp-outbox/_components/WhatsAppOutboxBoard.tsx",
  "kyc/_components/DecisionPanel.tsx",
] as const;

describe("admin date list layout", () => {
  it("allows long Lusaka timestamps to wrap instead of forcing nowrap", () => {
    for (const rel of LAYOUT_SURFACES) {
      const source = readFileSync(join(root, rel), "utf8");
      expect(source, rel).toContain("[overflow-wrap:anywhere]");
      expect(source, rel).not.toMatch(/formatLusakaDateTimeWithYear[\s\S]{0,200}whitespace-nowrap/);
    }
  });
});
