import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import UiPreviewLoading from "./loading";
import bem from "./ui-preview.messages.bem.json";
import en from "./ui-preview.messages.json";
import nya from "./ui-preview.messages.nya.json";

const PAGE = readFileSync(join(__dirname, "page.tsx"), "utf8");

describe("UI kit preview i18n", () => {
  it("defines every section label in EN, bem, and nya copies", () => {
    const keys = Object.keys(en.sections);
    for (const key of keys) {
      expect(en.sections[key as keyof typeof en.sections].length).toBeGreaterThan(1);
      expect(bem.sections[key as keyof typeof bem.sections]).toBeDefined();
      expect(nya.sections[key as keyof typeof nya.sections]).toBeDefined();
    }
  });

  it("loads copy from colocated message files instead of hardcoded page strings", () => {
    expect(PAGE).toContain("ui-preview.messages.json");
    expect(PAGE).not.toContain("Vergeo5 UI Kit Preview");
  });
});

describe("UI preview loading", () => {
  it("exports a skeleton component", () => {
    expect(UiPreviewLoading).toBeTypeOf("function");
  });
});
