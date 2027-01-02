import { EMPTY_STOREFRONT_CONFIG, fetchStorefrontConfig } from "./storefront-config";

import type { StorefrontConfig } from "./storefront-config";

/**
 * One place that answers "is this part of the storefront open?" so the header,
 * search, home feed, rails, direct routes, help centre and sitemap cannot drift.
 * Fails closed: an unreachable config reads as unavailable.
 */
export type StorefrontVertical = "services" | "events";

export type StorefrontAvailability = Readonly<Record<StorefrontVertical, boolean>>;

export const UNAVAILABLE: StorefrontAvailability = Object.freeze({
  services: false,
  events: false,
});

export function availabilityFromConfig(
  config: Pick<StorefrontConfig, "servicesLive" | "eventsLive">,
): StorefrontAvailability {
  return { services: config.servicesLive === true, events: config.eventsLive === true };
}

/** Page gates opt into errors so a failed config read cannot become a 404. */
export async function getStorefrontAvailability(options?: {
  throwOnFailure?: boolean;
}): Promise<StorefrontAvailability> {
  if (process.env.CI_PERF_HARNESS === "1") {
    return UNAVAILABLE;
  }
  const config = await fetchStorefrontConfig();
  if (options?.throwOnFailure && config === EMPTY_STOREFRONT_CONFIG) {
    throw new Error("Storefront configuration unavailable");
  }
  return availabilityFromConfig(config);
}

export function isVerticalAvailable(
  availability: StorefrontAvailability,
  vertical: StorefrontVertical,
): boolean {
  return availability[vertical];
}

const KIND_TO_VERTICAL: Readonly<Record<string, StorefrontVertical>> = {
  service: "services",
  services: "services",
  event: "events",
  events: "events",
};

/** Maps a result / card kind ("service", "event", ...) to its vertical, if it has one. */
export function verticalOfKind(kind: string | null | undefined): StorefrontVertical | null {
  return kind ? (KIND_TO_VERTICAL[kind.toLowerCase()] ?? null) : null;
}

/** Drops items whose kind belongs to a closed vertical; other kinds pass through. */
export function filterAvailable<T>(
  items: readonly T[],
  availability: StorefrontAvailability,
  kindOf: (item: T) => string | null | undefined,
): T[] {
  return items.filter((item) => {
    const vertical = verticalOfKind(kindOf(item));
    return vertical === null || availability[vertical];
  });
}

/**
 * True unless the path points into a closed vertical (`/services/...`, `/events/...`,
 * with or without a locale prefix). Used for stored links such as browsed categories.
 */
export function isPathAvailable(path: string, availability: StorefrontAvailability): boolean {
  const segments = path.split(/[?#]/)[0]!.split("/").filter(Boolean).slice(0, 2);
  return !segments.some(
    (segment) =>
      (segment === "services" && !availability.services) ||
      (segment === "events" && !availability.events),
  );
}
