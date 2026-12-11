import { describe, expect, it } from "vitest";

import { bookAVisitPath } from "../../../../lib/book-a-visit";

describe("bookAVisitPath", () => {
  it("builds the locale-prefixed pilot route", () => {
    expect(bookAVisitPath("en")).toBe("/en/book-a-visit");
    expect(bookAVisitPath("bem")).toBe("/bem/book-a-visit");
  });
});
