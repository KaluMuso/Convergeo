// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { VendorAuthChrome } from "./vendor-auth-chrome";

afterEach(() => cleanup());

describe("VendorAuthChrome", () => {
  it("uses shared glass on the header and a solid form panel", () => {
    const { container } = render(
      <VendorAuthChrome appName="Convergeo">
        <p>Form body</p>
      </VendorAuthChrome>,
    );
    const header = screen.getByText("Convergeo").closest("header");
    expect(header).toHaveClass("v-glass", "v-glass--bar");
    expect(screen.getByText("Form body").parentElement).toHaveClass("bg-surface");
    expect(container.querySelector("main .bg-surface")).toBeTruthy();
  });
});
