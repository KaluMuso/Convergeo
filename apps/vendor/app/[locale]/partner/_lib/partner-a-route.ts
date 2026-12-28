import { notFound } from "next/navigation";

import { isPartnerADemoEnabled } from "../../../../lib/partner-a-demo";

/** Server guard: 404 when Partner A demo is switched off. */
export function requirePartnerADemoRoute(): void {
  if (!isPartnerADemoEnabled()) {
    notFound();
  }
}
