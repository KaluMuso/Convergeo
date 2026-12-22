import { describe, expect, it, vi } from "vitest";

const redirect = vi.hoisted(() =>
  vi.fn((path: string) => {
    throw new Error(`REDIRECT:${path}`);
  }),
);
vi.mock("next/navigation", () => ({ redirect }));

import CalendarPage from "./page";

describe("/[locale]/calendar (C022)", () => {
  it("redirects to the events browse surface with all-dates window", async () => {
    await expect(CalendarPage({ params: Promise.resolve({ locale: "en" }) })).rejects.toThrow(
      "REDIRECT:/en/events?date_window=all",
    );
  });

  it("falls back to English events when locale is unknown", async () => {
    await expect(
      CalendarPage({ params: Promise.resolve({ locale: "xx" as "en" }) }),
    ).rejects.toThrow("REDIRECT:/en/events?date_window=all");
  });
});
