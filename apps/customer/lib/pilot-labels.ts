import type { PilotVerticalKind } from "./pilot-verticals";
import type { BrowseEmptyActionLabels } from "../app/[locale]/(shop)/_components/pilot/browse-empty-actions";
import type { ComingSoonPanelLabels } from "../app/[locale]/(shop)/_components/pilot/coming-soon-panel";

type CatalogPilotTranslator = (key: string) => string;

export function buildPilotEmptyActions(t: CatalogPilotTranslator): BrowseEmptyActionLabels {
  return {
    browseCategories: t("pilot.emptyActions.browseCategories"),
    askVergeo: t("pilot.emptyActions.askVergeo"),
    becomeVendor: t("pilot.emptyActions.becomeVendor"),
  };
}

export function buildComingSoonPanelLabels(
  t: CatalogPilotTranslator,
  kind: PilotVerticalKind,
): ComingSoonPanelLabels {
  return {
    badge: t("pilot.comingSoonBadge"),
    title: t(`pilot.${kind}.title`),
    body: t(`pilot.${kind}.body`),
    actions: buildPilotEmptyActions(t),
  };
}
