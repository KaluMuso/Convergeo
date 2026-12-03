// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { OrderYouSavedLine } from "./order-you-saved-line";

describe("OrderYouSavedLine", () => {
  it("renders the savings message when text is provided", () => {
    render(<OrderYouSavedLine text="You saved K12.34" />);
    expect(screen.getByTestId("order-you-saved")).toHaveTextContent("You saved K12.34");
  });
});
