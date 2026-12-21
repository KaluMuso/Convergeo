import { describe, expect, it, vi } from "vitest";

vi.mock("next/font/google", () => {
  const stub = (name: string) => (options: Record<string, unknown>) => ({
    className: name,
    variable: `--font-${name}`,
    ...options,
  });
  return {
    DM_Sans: stub("body"),
    Bricolage_Grotesque: stub("display"),
    JetBrains_Mono: stub("mono"),
  };
});

import { fontBody, fontDisplay, fontMono, fontVariables } from "./fonts";

describe("font pipeline", () => {
  it("exposes CSS variable class names for body, display and mono", () => {
    const classes = fontVariables();
    expect(classes).toContain(fontBody.variable);
    expect(classes).toContain(fontDisplay.variable);
    expect(classes).toContain(fontMono.variable);
  });

  it("preloads only the body face (display and mono opt out)", () => {
    expect(fontBody).toMatchObject({ preload: true, weight: ["400", "500", "600", "700"] });
    expect(fontDisplay).toMatchObject({
      preload: false,
      weight: ["400", "600", "700", "800"],
    });
    expect(fontMono).toMatchObject({ preload: false });
  });
});
