// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { readFileSync } from "node:fs";
import { join } from "node:path";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import WelcomeLoading from "./loading";

const PAGE = readFileSync(join(__dirname, "page.tsx"), "utf8");

afterEach(cleanup);

describe("welcome onboarding page", () => {
  it("redirects anonymous shoppers to login with a return path", () => {
    expect(PAGE).toContain("login?next=/${locale}/welcome");
    expect(PAGE).toContain("WelcomeForm");
  });

  it("streams a string-free loading skeleton", () => {
    const { container } = render(<WelcomeLoading />);
    expect(screen.getByTestId("welcome-loading")).toHaveAttribute("aria-hidden", "true");
    expect(container.textContent).toBe("");
  });
});
