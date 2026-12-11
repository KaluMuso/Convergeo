import { describe, expect, it } from "vitest";

import { verticalServicesDemoEnabled } from "./demo-gate";

describe("verticalServicesDemoEnabled", () => {
  it("requires the shell demo flag and the UI preview flag", () => {
    expect(
      verticalServicesDemoEnabled({
        NEXT_PUBLIC_ENABLE_VERTICAL_SHELL_DEMO: "true",
        NEXT_PUBLIC_ENABLE_UI_PREVIEW: "true",
      }),
    ).toBe(true);

    expect(
      verticalServicesDemoEnabled({
        NEXT_PUBLIC_ENABLE_VERTICAL_SHELL_DEMO: "true",
        NEXT_PUBLIC_ENABLE_UI_PREVIEW: "false",
      }),
    ).toBe(false);

    expect(
      verticalServicesDemoEnabled({
        NEXT_PUBLIC_ENABLE_VERTICAL_SHELL_DEMO: "false",
        NEXT_PUBLIC_ENABLE_UI_PREVIEW: "true",
      }),
    ).toBe(false);
  });
});
