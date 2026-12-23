// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import PostJobLoading from "./loading";

afterEach(cleanup);

describe("post-job loading state", () => {
  it("renders an aria-hidden route skeleton", () => {
    const { container } = render(<PostJobLoading />);
    expect(screen.getByTestId("post-job-loading")).toHaveAttribute("aria-hidden", "true");
    expect(container.textContent).toBe("");
  });
});
