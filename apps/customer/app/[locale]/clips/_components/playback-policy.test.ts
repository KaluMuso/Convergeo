import { describe, expect, it } from "vitest";

import {
  WATCH_STARTED_KEY,
  markWatchStarted,
  mayAutoplay,
  preferredRendition,
  readWatchStarted,
  type AutoplayInputs,
} from "./playback-policy";

/** A shopper on mobile data with the default data saver on, clip in view. */
const CELLULAR_DEFAULT: AutoplayInputs = {
  connection: "cellular",
  dataSaverOn: true,
  prefersReducedMotion: false,
  inView: true,
};

function memoryStorage(initial: Record<string, string> = {}) {
  const values = new Map(Object.entries(initial));
  return {
    getItem: (key: string) => values.get(key) ?? null,
    setItem: (key: string, value: string) => void values.set(key, value),
  };
}

describe("tap once, then flow (rule 3b)", () => {
  it("still waits for a tap before the first clip of a visit", () => {
    expect(mayAutoplay(CELLULAR_DEFAULT)).toBe(false);
    expect(mayAutoplay({ ...CELLULAR_DEFAULT, connection: "unknown" })).toBe(false);
  });

  it("plays the next clip on its own after one tap, on mobile data with saver on", () => {
    expect(mayAutoplay({ ...CELLULAR_DEFAULT, watchStartedThisVisit: true })).toBe(true);
    expect(
      mayAutoplay({ ...CELLULAR_DEFAULT, connection: "unknown", watchStartedThisVisit: true }),
    ).toBe(true);
  });

  it("keeps flowing clips at the smaller 480p file off Wi-Fi", () => {
    expect(preferredRendition(true, "cellular")).toBe("480p");
    expect(preferredRendition(false, "unknown")).toBe("480p");
  });

  it("never starts a clip that is not on screen", () => {
    expect(mayAutoplay({ ...CELLULAR_DEFAULT, inView: false, watchStartedThisVisit: true })).toBe(
      false,
    );
  });

  it("stops for reduced motion, Save-Data or an ops pause even after a tap", () => {
    const started = { ...CELLULAR_DEFAULT, watchStartedThisVisit: true };
    expect(mayAutoplay({ ...started, prefersReducedMotion: true })).toBe(false);
    expect(mayAutoplay({ ...started, autoplayHeld: true })).toBe(false);
    expect(mayAutoplay({ ...started, connection: "wifi", autoplayHeld: true })).toBe(false);
  });

  it("leaves the Wi-Fi rule as it was before any tap", () => {
    expect(mayAutoplay({ ...CELLULAR_DEFAULT, connection: "wifi", dataSaverOn: false })).toBe(true);
    expect(mayAutoplay({ ...CELLULAR_DEFAULT, connection: "wifi" })).toBe(false);
  });
});

describe("remembering the first tap for this visit", () => {
  it("is not started until marked, then is started", () => {
    const storage = memoryStorage();
    expect(readWatchStarted(storage)).toBe(false);

    markWatchStarted(storage);

    expect(readWatchStarted(storage)).toBe(true);
    expect(storage.getItem(WATCH_STARTED_KEY)).toBe("1");
  });

  it("treats missing or broken storage as not started", () => {
    expect(readWatchStarted(undefined)).toBe(false);
    const broken = {
      getItem: () => {
        throw new Error("blocked");
      },
    };
    expect(readWatchStarted(broken)).toBe(false);
    expect(() =>
      markWatchStarted({
        setItem: () => {
          throw new Error("blocked");
        },
      }),
    ).not.toThrow();
  });
});
