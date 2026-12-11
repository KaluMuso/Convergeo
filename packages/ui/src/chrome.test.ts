import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import { chromeClass } from "./chrome";

describe("chromeClass", () => {
  it("maps placements to solid chrome classes", () => {
    expect(chromeClass()).toBe("v-chrome v-chrome--top");
    expect(chromeClass("bottom")).toBe("v-chrome v-chrome--bottom");
    expect(chromeClass("side")).toBe("v-chrome v-chrome--side");
  });

  it("never includes glass classes", () => {
    expect(chromeClass("top")).not.toContain("glass");
  });

  it("css paints solid black with no blur", () => {
    const css = readFileSync(join(__dirname, "styles/base.css"), "utf8");
    const block = css.slice(css.indexOf(".v-chrome {"), css.indexOf(".v-chrome--top"));
    expect(block).toContain("background: #000000");
    expect(block).toContain("backdrop-filter: none");
    expect(block).not.toMatch(/blur\(/);
  });
});
