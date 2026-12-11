export type BusinessGate = {
  accessToken: string | null;
  eligible: boolean;
};

/** D36: supplies routes are omitted (404) unless the buyer is verified business. */
export function suppliesRouteAllowed(
  gate: BusinessGate,
): gate is BusinessGate & { accessToken: string } {
  return gate.eligible && gate.accessToken !== null;
}
