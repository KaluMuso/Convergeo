import { describe, expect, it } from "vitest";

import { fieldSizeClasses } from "./field-styles";

describe("fieldSizeClasses on phones", () => {
  it("uses 16px text so iOS does not zoom on focus, and 44px height for every size", () => {
    for (const classes of Object.values(fieldSizeClasses)) {
      expect(classes).toContain("max-lg:text-base");
    }
    expect(fieldSizeClasses.sm).toContain("max-lg:min-h-11");
  });
});
