import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

import * as eventPageSegment from "./page";

const pageSource = readFileSync(join(dirname(fileURLToPath(import.meta.url)), "page.tsx"), "utf8");

/**
 * Regression for #1358 — see docs/ops/incidents/1358-event-page-500-repro.md.
 * Exporting segment `revalidate` while calling `cookies()` yields HTTP 500 with
 * digest `DYNAMIC_SERVER_USAGE` under `next start` (staging-shaped).
 */
describe("EventDetailPage ISR + cookies conflict", () => {
  it("does not export segment revalidate alongside cookies() usage", () => {
    expect(eventPageSegment).not.toHaveProperty("revalidate");
    expect(eventPageSegment.dynamic).toBe("force-dynamic");
    expect(pageSource).toContain("cookies()");
    expect(pageSource).not.toMatch(/export const revalidate\s*=/);
  });
});
