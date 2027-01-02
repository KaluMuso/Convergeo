import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

const here = dirname(fileURLToPath(import.meta.url));
const read = (name: string) => readFileSync(join(here, name), "utf8");

describe("WhatsApp inbox layout tokens", () => {
  it("guards narrow widths and semantic colours for light and dark", () => {
    const inbox = read("WhatsAppInboundInbox.tsx");
    const workspace = read("SupportWorkspace.tsx");
    expect(workspace).toContain("min-w-0");
    expect(workspace).toContain("overflow-x-clip");
    expect(workspace).toContain("text-text");
    expect(workspace).toContain("admin-segmented");
    for (const token of [
      "min-w-0",
      "overflow-x-clip",
      "text-text",
      "border-border",
      "bg-surface",
      "min-h-11",
      "lg:grid-cols-2",
    ]) {
      expect(inbox, token).toContain(token);
    }
    expect(inbox).not.toContain("dangerouslySetInnerHTML");
  });
});
