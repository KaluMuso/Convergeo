import { readFileSync } from "node:fs";
import { join } from "node:path";

import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { SkipLink } from "./skip-link";

describe("SkipLink (#1360)", () => {
  it("points at the page's main landmark", () => {
    render(<SkipLink mainId="shop-main" label="Skip to content" />);

    const link = screen.getByRole("link", { name: "Skip to content" });
    expect(link.getAttribute("href")).toBe("#shop-main");
  });

  it.each(["../layout.tsx", "../../account/layout.tsx"])(
    "comes before the utility strip and the header in %s",
    (layout) => {
      const source = readFileSync(join(__dirname, layout), "utf8");
      const skip = source.indexOf("<SkipLink");

      expect(skip).toBeGreaterThan(-1);
      expect(skip).toBeLessThan(source.indexOf("<TopUtilityBarSlot"));
      expect(skip).toBeLessThan(source.indexOf("<ShopHeaderSlot"));
    },
  );
});
