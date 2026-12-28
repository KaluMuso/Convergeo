// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { Stepper } from "./stepper";

const steps = [
  { key: "items", label: "Items" },
  { key: "delivery", label: "Delivery" },
  { key: "pay", label: "Pay" },
  { key: "review", label: "Review" },
];

// No vitest globals in this package, so nothing unmounts between tests by itself.
afterEach(cleanup);

describe("Stepper", () => {
  it("renders done, current, and upcoming states", () => {
    render(
      <Stepper
        steps={steps}
        currentStep={1}
        doneIndicator={<span data-testid="done-icon">D</span>}
        stepAnnouncement={(current, total) => `step ${current} of ${total}`}
      />,
    );

    expect(screen.getByTestId("done-icon")).toBeInTheDocument();
    expect(screen.getByText("2")).toBeInTheDocument();
    expect(screen.getByText("4")).toBeInTheDocument();
    expect(screen.getByText("Delivery")).toHaveClass("text-primary");
    expect(screen.getByText("Review")).toHaveClass("text-text-3");
  });

  it("announces step position for screen readers", () => {
    const { container } = render(
      <Stepper
        steps={steps}
        currentStep={1}
        doneIndicator={<span>D</span>}
        stepAnnouncement={(current, total) => `step ${current} of ${total}`}
      />,
    );
    const announcement = container.querySelector(".sr-only");
    expect(announcement).toHaveTextContent("step 2 of 4");
  });

  it("draws the line at the circle centres, behind the circles, not over the labels", () => {
    const { container } = render(
      <Stepper
        steps={steps}
        currentStep={1}
        doneIndicator={<span>D</span>}
        stepAnnouncement={(current, total) => `step ${current} of ${total}`}
      />,
    );
    const line = screen.getByTestId("stepper-connectors");
    expect(line).toHaveClass("absolute", "top-[calc(1.375rem-1px)]");
    expect(line).not.toHaveClass("-mt-6");
    // Four steps: the line starts and ends at the middle of the first and last circle.
    expect(line.style.left).toBe("12.5%");
    expect(line.style.right).toBe("12.5%");
    expect(line.children).toHaveLength(3);
    // The first connector is done (before the current step), the rest are not.
    expect(line.children[0]).toHaveClass("bg-primary");
    expect(line.children[1]).toHaveClass("bg-border");
    // The circles sit above the line.
    expect(container.querySelector("ol")).toHaveClass("relative", "z-[1]");
  });
});
