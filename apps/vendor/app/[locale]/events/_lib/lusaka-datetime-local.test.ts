import { afterAll, beforeAll, describe, expect, it } from "vitest";

import {
  defaultEndsAtForStart,
  draftToPayload,
  toInstanceDraft,
  type InstanceDraft,
} from "../_components/instance-editor";

import { isoToLusakaDatetimeLocal, lusakaDatetimeLocalToIso } from "./lusaka-datetime-local";

const ZONES = ["UTC", "Africa/Lusaka", "America/New_York"] as const;

function withTz<T>(zone: string, run: () => T): T {
  const previous = process.env.TZ;
  process.env.TZ = zone;
  try {
    return run();
  } finally {
    if (previous === undefined) {
      delete process.env.TZ;
    } else {
      process.env.TZ = previous;
    }
  }
}

describe("lusaka datetime-local helpers", () => {
  it("maps an ISO instant to Lusaka wall-clock text", () => {
    expect(isoToLusakaDatetimeLocal("2026-01-03T00:30:00+02:00")).toBe("2026-01-03T00:30");
    expect(isoToLusakaDatetimeLocal("2026-09-12T18:00:00+02:00")).toBe("2026-09-12T18:00");
  });

  it("serializes Lusaka wall-clock text back to the same instant", () => {
    const iso = "2026-01-03T00:30:00.000Z";
    const local = "2026-01-03T02:30";
    expect(lusakaDatetimeLocalToIso(local)).toBe(iso);
    expect(isoToLusakaDatetimeLocal(iso)).toBe(local);
  });
});

describe.each(ZONES)("event instance times in %s", (zone) => {
  beforeAll(() => {
    process.env.TZ = zone;
  });

  afterAll(() => {
    delete process.env.TZ;
  });

  const START_ISO = "2026-01-03T00:30:00.000Z";
  const END_ISO = "2026-01-03T02:30:00.000Z";
  const RECURRENCE_ISO = "2026-12-31T21:59:00.000Z";

  it("loads, shows Lusaka wall clock just after midnight, and saves without drift", () => {
    const loaded = toInstanceDraft({
      id: "inst-1",
      starts_at: START_ISO,
      ends_at: END_ISO,
      capacity: 40,
    });
    expect(loaded.startsAt).toBe("2026-01-03T02:30");
    expect(loaded.endsAt).toBe("2026-01-03T04:30");
    const payload = draftToPayload([loaded]);
    expect(payload[0]?.starts_at).toBe(START_ISO);
    expect(payload[0]?.ends_at).toBe(END_ISO);
  });

  it("round-trips recurrence_until through Lusaka helpers", () => {
    const shown = isoToLusakaDatetimeLocal(RECURRENCE_ISO);
    expect(shown).toBe("2026-12-31T23:59");
    expect(lusakaDatetimeLocalToIso(shown)).toBe(RECURRENCE_ISO);
  });

  it("defaults a new end two Lusaka hours after the start", () => {
    expect(defaultEndsAtForStart("2026-09-12T23:00")).toBe("2026-09-13T01:00");
  });

  it("keeps an unchanged draft payload identical across save", () => {
    const draft: InstanceDraft = {
      key: "a",
      startsAt: "2026-06-01T09:00",
      endsAt: "2026-06-01T11:00",
      capacity: "10",
    };
    expect(withTz(zone, () => draftToPayload([draft]))).toEqual([
      {
        starts_at: "2026-06-01T07:00:00.000Z",
        ends_at: "2026-06-01T09:00:00.000Z",
        capacity: 10,
      },
    ]);
  });
});
