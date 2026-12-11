import { primaryAction, type PrimaryAction } from "@vergeo/ui/src/primary-action";

export type ServiceExperienceFlags = {
  /** Storefront flag `vertical_shell_v2`. */
  verticalShellV2: boolean;
  /** Existing services pilot gate. */
  servicesLive: boolean;
};

/**
 * Live book CTA only when shell v2 and the services pilot are both on.
 * The archetype stays bookable. When `servicesLive` is off, `primaryAction`
 * resolves that archetype to a disabled coming-soon action.
 */
export function serviceExperienceAction(flags: ServiceExperienceFlags): PrimaryAction {
  return primaryAction(
    "services",
    "bookable",
    { verticalExperiencesV1: flags.verticalShellV2 && flags.servicesLive },
    { verifiedBuyer: false, quantity: 1 },
  );
}

/** Map a `primaryAction` label key onto the `verticals.primaryAction` catalog. */
export function serviceActionLabel(
  action: PrimaryAction,
  primaryLabels: Record<string, string>,
): string {
  const leaf = action.labelKey.startsWith("primaryAction.")
    ? action.labelKey.slice("primaryAction.".length)
    : action.labelKey;
  return primaryLabels[leaf] ?? leaf;
}
