import { describe, expect, it } from "vitest";

import { getPickerLocales, LOCALES } from "./locales";

describe("getPickerLocales", () => {
  it("hides zh and sw by default", () => {
    expect(getPickerLocales(undefined)).toEqual(["en", "bem", "nya", "fr"]);
  });
  it("adds only the locales named in the flag", () => {
    expect(getPickerLocales("zh")).toEqual(["en", "bem", "nya", "fr", "zh"]);
    expect(getPickerLocales("zh, sw")).toEqual(["en", "bem", "nya", "fr", "zh", "sw"]);
  });
  it("ignores unknown or non-flaggable codes", () => {
    expect(getPickerLocales("ar,bem")).toEqual(["en", "bem", "nya", "fr"]);
  });
  it("always keeps the current locale visible", () => {
    expect(getPickerLocales(undefined, "sw")).toContain("sw");
  });
  it("routes sw", () => {
    expect(LOCALES).toContain("sw");
  });
});
