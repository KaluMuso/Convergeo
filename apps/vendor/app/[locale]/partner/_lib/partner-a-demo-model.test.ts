import { describe, expect, it } from "vitest";

import {
  applyHandoverCode,
  canReceiveParcel,
  createInitialPartnerParcels,
  isPartnerParcelLate,
  partnerParcelListMode,
  PARTNER_A_HANDOVER_DEMO_CODE,
  PARTNER_HANDOVER_MAX_ATTEMPTS,
  receiveParcel,
  sendParcelOnTrip,
  sortPartnerParcels,
} from "./partner-a-demo-model";

describe("Partner A demo model", () => {
  it("sorts late parcels first", () => {
    const seed = createInitialPartnerParcels();
    const sorted = sortPartnerParcels(seed);
    const lateFlags = sorted.map((p) => isPartnerParcelLate(p));
    const firstLate = lateFlags.indexOf(true);
    const lastLate = lateFlags.lastIndexOf(true);
    if (firstLate === -1) {
      expect(lastLate).toBe(-1);
      return;
    }
    for (let i = 0; i < firstLate; i += 1) {
      expect(lateFlags[i]).toBe(false);
    }
    for (let i = lastLate + 1; i < lateFlags.length; i += 1) {
      expect(lateFlags[i]).toBe(false);
    }
  });

  it("shows limited card for in-transit inbound regional parcels", () => {
    const inbound = createInitialPartnerParcels().find((p) => p.number === "PA-DEMO-301")!;
    expect(partnerParcelListMode(inbound, "coppervale")).toBe("limited");
    expect(partnerParcelListMode(inbound, "lusaka_hub")).toBe("full");
  });

  it("receives at hub and at town", () => {
    const collected = createInitialPartnerParcels().find((p) => p.number === "PA-DEMO-101")!;
    expect(canReceiveParcel(collected, "lusaka_hub")).toBe(true);
    const atHub = receiveParcel(collected, "lusaka_hub");
    expect(atHub?.step).toBe("received_lusaka");

    const onTrip = sendParcelOnTrip(atHub!, "coppervale");
    expect(onTrip?.step).toBe("on_the_way");
    const atTown = receiveParcel(onTrip!, "coppervale");
    expect(atTown?.step).toBe("ready_for_customer");
  });

  it("locks handover after five wrong codes", () => {
    let parcel = createInitialPartnerParcels().find((p) => p.number === "PA-DEMO-401")!;
    for (let i = 0; i < PARTNER_HANDOVER_MAX_ATTEMPTS - 1; i += 1) {
      const res = applyHandoverCode(parcel, "000000", "mangrove_bay");
      expect(res.ok).toBe(false);
      if (res.ok) {
        throw new Error("expected failure");
      }
      expect(res.locked).toBe(false);
      parcel = res.parcel;
    }
    const final = applyHandoverCode(parcel, "000000", "mangrove_bay");
    expect(final.ok).toBe(false);
    if (final.ok) {
      throw new Error("expected failure");
    }
    expect(final.locked).toBe(true);
    expect(final.parcel.handoverLocked).toBe(true);

    const ok = applyHandoverCode(
      createInitialPartnerParcels().find((p) => p.number === "PA-DEMO-401")!,
      PARTNER_A_HANDOVER_DEMO_CODE,
      "mangrove_bay",
    );
    expect(ok.ok).toBe(true);
    expect(ok.parcel.step).toBe("collected_by_customer");
  });

  it("send trip skips parcels whose destination does not match the trip town", () => {
    const mangroveParcel = createInitialPartnerParcels().find((p) => p.number === "PA-DEMO-202")!;
    expect(sendParcelOnTrip(mangroveParcel, "coppervale")).toBeNull();
    expect(sendParcelOnTrip(mangroveParcel, "mangrove_bay")?.step).toBe("on_the_way");

    const coppervaleParcel = createInitialPartnerParcels().find((p) => p.number === "PA-DEMO-201")!;
    expect(sendParcelOnTrip(coppervaleParcel, "mangrove_bay")).toBeNull();
    expect(sendParcelOnTrip(coppervaleParcel, "coppervale")?.step).toBe("on_the_way");
  });

  it("send trip skips bad parcels without blocking others", () => {
    const seed = createInitialPartnerParcels();
    const sendable = seed.filter(
      (p) => p.step === "received_lusaka" && p.destinationOffice === "coppervale",
    );
    const mixed = [
      ...sendable,
      seed.find((p) => p.step === "packed")!,
      seed.find((p) => p.number === "PA-DEMO-202")!,
    ];
    const results = mixed.map((p) => sendParcelOnTrip(p, "coppervale"));
    expect(results.filter(Boolean)).toHaveLength(sendable.length);
  });
});
