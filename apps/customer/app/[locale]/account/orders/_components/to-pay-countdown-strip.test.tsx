// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen, act } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ToPayCountdownStrip } from "./to-pay-countdown-strip";

const withinLabels = {
  withinMinutes: "Pay within {minutes}m",
  withinHoursOnly: "Pay within {hours}h",
  withinHoursMinutes: "Pay within {hours}h {minutes}m",
  withinDaysHoursMinutes: "Pay within {days}d {hours}h {minutes}m",
  expired: "Expired",
};

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date("2026-12-10T10:00:00Z"));
});

describe("ToPayCountdownStrip", () => {
  it('shows "Pay within" hours and minutes when at least one hour remains', () => {
    const payBy = new Date("2026-12-10T11:48:00Z").toISOString();
    render(
      <ToPayCountdownStrip
        payBy={payBy}
        headline="Headline"
        withinLabels={withinLabels}
        ariaLabelTemplate="Time left: {time}"
      />,
    );
    expect(screen.getByTestId("to-pay-within")).toHaveTextContent("Pay within 1h 48m");
  });

  it("shows minutes only under one hour", () => {
    const payBy = new Date("2026-12-10T10:12:00Z").toISOString();
    render(
      <ToPayCountdownStrip
        payBy={payBy}
        headline="Headline"
        withinLabels={withinLabels}
        ariaLabelTemplate="Time left: {time}"
      />,
    );
    expect(screen.getByTestId("to-pay-within")).toHaveTextContent("Pay within 12m");
  });

  it("shows Expired and notifies once when the window ends", () => {
    const onExpired = vi.fn();
    const payBy = new Date("2026-12-10T10:05:00Z").toISOString();
    render(
      <ToPayCountdownStrip
        payBy={payBy}
        headline="Headline"
        withinLabels={withinLabels}
        ariaLabelTemplate="Time left: {time}"
        onExpired={onExpired}
      />,
    );
    expect(screen.getByTestId("to-pay-within")).toBeInTheDocument();
    act(() => {
      vi.advanceTimersByTime(5 * 60_000);
    });
    expect(screen.getByTestId("to-pay-expired")).toHaveTextContent("Expired");
    expect(onExpired).toHaveBeenCalledTimes(1);
  });

  it("updates the label on a minute tick, not every second", () => {
    const payBy = new Date("2026-12-10T10:02:30Z").toISOString();
    render(
      <ToPayCountdownStrip
        payBy={payBy}
        headline="Headline"
        withinLabels={withinLabels}
        ariaLabelTemplate="Time left: {time}"
      />,
    );
    expect(screen.getByTestId("to-pay-within")).toHaveTextContent("Pay within 3m");
    act(() => {
      vi.advanceTimersByTime(30_000);
    });
    expect(screen.getByTestId("to-pay-within")).toHaveTextContent("Pay within 3m");
    act(() => {
      vi.advanceTimersByTime(30_000);
    });
    expect(screen.getByTestId("to-pay-within")).toHaveTextContent("Pay within 2m");
  });
});
