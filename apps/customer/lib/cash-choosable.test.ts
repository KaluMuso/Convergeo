import { beforeEach, describe, expect, it, vi } from "vitest";

const readFlag = vi.fn<(flag: string) => Promise<boolean>>();
const amounts = vi.fn<() => Promise<{ codCapNgwee: number | null; payoutThresholdNgwee: null }>>();
vi.mock("./shops-pilot-display", () => ({
  readPublicFeatureFlag: (f: string) => readFlag(f),
  fetchPublicPilotAmounts: () => amounts(),
}));

import { isCashChoosable, readCashChoosable, readCashOffer } from "./cash-choosable";

function setFlags(on: Record<string, boolean>) {
  readFlag.mockImplementation(async (flag) => on[flag] === true);
}

describe("readCashChoosable", () => {
  beforeEach(() => readFlag.mockReset());

  it("is hidden on today's live settings (cash flag off, contact-phone on)", async () => {
    setFlags({ checkout_unverified_contact_phone: true });
    expect(await readCashChoosable()).toBe(false);
  });

  it("shows with pay_at_door and courier_dispatch off and both contact-phone flags on", async () => {
    setFlags({
      pay_at_door: false,
      courier_dispatch: false,
      cod_unverified_contact_phone: true,
      checkout_unverified_contact_phone: true,
    });
    expect(await readCashChoosable()).toBe(true);
    expect(readFlag).not.toHaveBeenCalledWith("pay_at_door");
    expect(readFlag).not.toHaveBeenCalledWith("courier_dispatch");
  });

  it("is hidden when only the cash flag is on (API would refuse the typed phone)", async () => {
    setFlags({ cod_unverified_contact_phone: true });
    expect(await readCashChoosable()).toBe(false);
  });

  it("is hidden when flags cannot be read", async () => {
    setFlags({});
    expect(await readCashChoosable()).toBe(false);
    expect(isCashChoosable({ codUnverifiedPhone: true, contactPhone: false })).toBe(false);
  });
});

describe("readCashOffer", () => {
  const pilot = {
    cod_unverified_contact_phone: true,
    checkout_unverified_contact_phone: true,
  };
  beforeEach(() => {
    readFlag.mockReset();
    amounts.mockReset();
  });

  it("returns the real limit when cash can be chosen", async () => {
    setFlags(pilot);
    amounts.mockResolvedValue({ codCapNgwee: 50_000, payoutThresholdNgwee: null });
    expect(await readCashOffer()).toEqual({ capNgwee: 50_000 });
  });

  it("follows a changed limit", async () => {
    setFlags(pilot);
    amounts.mockResolvedValue({ codCapNgwee: 30_000, payoutThresholdNgwee: null });
    expect(await readCashOffer()).toEqual({ capNgwee: 30_000 });
  });

  it("is null on today's live settings", async () => {
    setFlags({ checkout_unverified_contact_phone: true });
    amounts.mockResolvedValue({ codCapNgwee: 50_000, payoutThresholdNgwee: null });
    expect(await readCashOffer()).toBeNull();
  });

  it("is null when the limit is unknown", async () => {
    setFlags(pilot);
    amounts.mockResolvedValue({ codCapNgwee: null, payoutThresholdNgwee: null });
    expect(await readCashOffer()).toBeNull();
  });
});
