import { beforeEach, describe, expect, it, vi } from "vitest";

const readFlag = vi.fn<(flag: string) => Promise<boolean>>();
vi.mock("./shops-pilot-display", () => ({ readPublicFeatureFlag: (f: string) => readFlag(f) }));

import { isCashChoosable, readCashChoosable } from "./cash-choosable";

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
