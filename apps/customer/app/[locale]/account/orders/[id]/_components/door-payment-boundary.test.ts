import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

import { fillTemplate } from "./door-payment";

/**
 * #1583: the order page is a server component and DoorPaymentBlock is a client
 * component. Next cannot serialise a function across that line, so a function in
 * the labels crashed the whole page ("Something went wrong") as soon as a pay-at-the-door
 * order had a dispatch. Labels must be plain strings.
 */
describe("door payment labels cross the server/client boundary as text", () => {
  const page = readFileSync(resolve(__dirname, "../page.tsx"), "utf8");
  const start = page.indexOf("<DoorPaymentBlock");
  const end = page.indexOf("/>", page.indexOf("labels={{", start));
  // `apiErrorMessages((key) => ...)` runs on the server and yields plain strings.
  const block = page
    .slice(start, end)
    .replace(/apiErrorMessages\(\(key\) => commonT\(key as never\)\)/, "apiErrorMessages()");

  it("finds the DoorPaymentBlock labels in the page", () => {
    expect(block).toContain("labels={{");
  });

  it("passes no function values in the labels", () => {
    expect(block).not.toMatch(/=>/);
  });

  it("fills {amount} and {count} on the client", () => {
    expect(fillTemplate("Pay {amount} now", { amount: "K450.00" })).toBe("Pay K450.00 now");
    expect(fillTemplate("{count} tries left", { count: "2" })).toBe("2 tries left");
    expect(fillTemplate("no placeholders", { amount: "K1" })).toBe("no placeholders");
  });
});
