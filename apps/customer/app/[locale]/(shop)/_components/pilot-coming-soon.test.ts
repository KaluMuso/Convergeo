import { beforeEach, describe, expect, it, vi } from "vitest";

const { fetchStorefrontConfigMock } = vi.hoisted(() => ({
  fetchStorefrontConfigMock: vi.fn(),
}));

vi.mock("../../../../lib/storefront-config", () => ({
  fetchStorefrontConfig: fetchStorefrontConfigMock,
}));

import { isPilotAreaLive } from "./pilot-coming-soon";

const base = { servicesLive: false, eventsLive: false };

describe("isPilotAreaLive", () => {
  beforeEach(() => fetchStorefrontConfigMock.mockReset());

  it("is closed by default for both areas", async () => {
    fetchStorefrontConfigMock.mockResolvedValue(base);
    expect(await isPilotAreaLive("services")).toBe(false);
    expect(await isPilotAreaLive("events")).toBe(false);
  });

  it("opens each area independently", async () => {
    fetchStorefrontConfigMock.mockResolvedValue({ ...base, servicesLive: true });
    expect(await isPilotAreaLive("services")).toBe(true);
    expect(await isPilotAreaLive("events")).toBe(false);
  });
});
