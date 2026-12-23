import { describe, expect, it, vi } from "vitest";

const { notFound } = vi.hoisted(() => {
  const notFound = vi.fn(() => {
    throw new Error("NEXT_NOT_FOUND");
  });
  return { notFound };
});

vi.mock("next/navigation", () => ({ notFound }));

import LocaleCatchAllPage from "./page";

describe("locale catch-all route", () => {
  it("delegates unknown paths to the locale not-found page", () => {
    expect(() => LocaleCatchAllPage()).toThrow("NEXT_NOT_FOUND");
    expect(notFound).toHaveBeenCalledTimes(1);
  });
});
