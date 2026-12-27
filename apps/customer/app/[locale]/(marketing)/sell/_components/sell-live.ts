/**
 * Which optional parts of the platform are switched on. The Sell page names a
 * feature only when its flag is on (#1735); anything unknown counts as off.
 */
export type SellLive = Readonly<{ services: boolean; events: boolean; supplies: boolean }>;

export const NOTHING_LIVE: SellLive = Object.freeze({
  services: false,
  events: false,
  supplies: false,
});

/** True when every vertical the full marketing copy names is on. */
export const allLive = (live: SellLive): boolean => live.services && live.events && live.supplies;
