import { loadNamespace, type Locale } from "@vergeo/i18n";
import { createTranslator } from "next-intl";

import {
  getStorefrontAvailability,
  isVerticalAvailable,
} from "../../../../lib/storefront-availability";

export type PilotArea = "services" | "events";

/**
 * Pilot gate (S5): services and events are "coming soon" until the API flags
 * `services_live` / `events_live` are ON. The API enforces the same flags on every
 * booking / ticket call, so this only decides whether the buttons are shown.
 * Fails closed: an unreachable config reads as "coming soon".
 */
export async function isPilotAreaLive(area: PilotArea): Promise<boolean> {
  return isVerticalAvailable(await getStorefrontAvailability(), area);
}

export async function PilotComingSoon({ locale, area }: { locale: string; area: PilotArea }) {
  const messages = await loadNamespace(locale as Locale, "common");
  const t = createTranslator({ locale, messages, namespace: "common" });
  return (
    <section
      className="rounded-lg border border-border bg-bg-2 p-5 text-sm text-text-2"
      data-testid={`${area}-coming-soon`}
    >
      {t(area === "services" ? "servicesComingSoon" : "eventsComingSoon")}
    </section>
  );
}
