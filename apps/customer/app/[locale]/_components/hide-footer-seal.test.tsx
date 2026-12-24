import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { HideFooterSeal } from "./hide-footer-seal";

describe("HideFooterSeal", () => {
  it("hides only the footer escrow seal", () => {
    const { getByTestId } = render(<HideFooterSeal />);
    const css = getByTestId("hide-footer-seal").textContent ?? "";
    expect(css).toContain(".v-footer__seal");
    expect(css).toContain("display:none");
    expect(css).not.toContain("v-footer__payment");
  });
});
