import { describe, expect, it } from "vitest";

import { pageKeyFromPath } from "./page-key";

describe("pageKeyFromPath locale prefixes", () => {
  it.each(["en", "bem", "nya", "fr", "zh", "sw"])("strips /%s", (locale) => {
    expect(pageKeyFromPath(`/${locale}`)).toBe("home");
    expect(pageKeyFromPath(`/${locale}/search`)).toBe(pageKeyFromPath("/en/search"));
  });
});
