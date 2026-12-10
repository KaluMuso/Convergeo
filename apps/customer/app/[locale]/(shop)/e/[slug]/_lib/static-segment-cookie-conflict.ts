/**
 * Models Next.js App Router production behavior for #1358:
 * a segment with ISR `revalidate` cannot call `cookies()` during render
 * (`DYNAMIC_SERVER_USAGE` → HTTP 500 under `next start`).
 */
export type EventSegmentRuntimePolicy = {
  revalidate?: number;
  dynamic?: string;
};

export function segmentUsesStaticIsrShell(policy: EventSegmentRuntimePolicy): boolean {
  if (policy.dynamic === "force-dynamic") {
    return false;
  }
  return policy.revalidate !== undefined;
}

export const DYNAMIC_SERVER_USAGE = "DYNAMIC_SERVER_USAGE";

export class DynamicServerUsageError extends Error {
  readonly digest = DYNAMIC_SERVER_USAGE;

  constructor() {
    super(
      "Dynamic server usage: Route /e/[slug] could not be rendered statically because it used `cookies`.",
    );
    this.name = "DynamicServerUsageError";
  }
}

/**
 * Throws the same digest staging/Vercel surfaced when ISR revalidate +
 * `cookies()` are combined (see docs/ops/incidents/1358-event-page-500-repro.md).
 */
export async function assertSegmentAllowsRequestCookies(
  policy: EventSegmentRuntimePolicy,
  accessRequestCookies: () => Promise<unknown>,
): Promise<void> {
  if (segmentUsesStaticIsrShell(policy)) {
    throw new DynamicServerUsageError();
  }
  await accessRequestCookies();
}
