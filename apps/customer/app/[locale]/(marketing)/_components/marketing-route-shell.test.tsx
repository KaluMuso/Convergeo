// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import marketing from "../../../../../../packages/i18n/messages/en/marketing.json";

import { MarketingRouteError } from "./marketing-route-error";
import { MarketingRouteLoading } from "./marketing-route-loading";

vi.mock("next/navigation", () => ({ useParams: () => ({ locale: "en" }) }));
vi.mock("@vergeo/observability", () => ({ useReportClientError: vi.fn() }));

afterEach(cleanup);

describe("marketing route shell", () => {
  it("loading skeleton targets the marketing main landmark", () => {
    render(<MarketingRouteLoading />);
    const root = screen.getByTestId("marketing-loading");
    expect(root).toHaveAttribute("id", "marketing-main");
    expect(root).toHaveAttribute("aria-busy", "true");
    expect(screen.getAllByTestId("skeleton").length).toBeGreaterThan(0);
  });

  it("error boundary offers retry and keeps chrome landmarks", () => {
    const reset = vi.fn();
    render(<MarketingRouteError error={new Error("boom")} reset={reset} />);
    expect(screen.getByTestId("marketing-error")).toHaveAttribute("id", "marketing-main");
    fireEvent.click(screen.getByRole("button", { name: marketing.error.retry }));
    expect(reset).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("link", { name: marketing.error.help })).toHaveAttribute(
      "href",
      "/en/help",
    );
  });
});
