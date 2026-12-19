// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import marketing from "../../../../../../../packages/i18n/messages/en/marketing.json";

import { MarketingRouteError, MarketingRouteLoading } from "./marketing-route-chrome";

vi.mock("next/navigation", () => ({ useParams: () => ({ locale: "en" }) }));
vi.mock("@vergeo/observability", () => ({ useReportClientError: vi.fn() }));

afterEach(cleanup);

describe("MarketingRouteLoading", () => {
  it.each([
    ["help-loading", "help", marketing.help.loading],
    ["beta-loading", "form", marketing.beta.loading],
  ] as const)("%s exposes an sr-only loading label", (testId, variant, label) => {
    render(<MarketingRouteLoading testId={testId} label={label} variant={variant} />);
    expect(screen.getByTestId(testId)).toHaveAttribute("role", "status");
    expect(screen.getByText(label)).toHaveClass("sr-only");
  });
});

describe("MarketingRouteError", () => {
  it("retries and links home and help", () => {
    const reset = vi.fn();
    render(<MarketingRouteError error={new Error("boom")} reset={reset} />);
    expect(screen.getByRole("alert")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: marketing.error.retry }));
    expect(reset).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("link", { name: marketing.error.help })).toHaveAttribute(
      "href",
      "/en/help",
    );
  });
});
