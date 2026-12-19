"use client";

import { useEffect, useState } from "react";

import { createBusinessApiClient } from "../app/[locale]/account/business/_components/business-api";
import { getReadyCustomerSession } from "./customer-session";

export function useWholesaleEligibility(): boolean {
  const [eligible, setEligible] = useState(false);

  useEffect(() => {
    let cancelled = false;
    const run = async (): Promise<void> => {
      const session = await getReadyCustomerSession();
      if (!session?.access_token) {
        if (!cancelled) {
          setEligible(false);
        }
        return;
      }
      try {
        const client = createBusinessApiClient(() => session.access_token);
        const status = await client.getStatus();
        if (!cancelled) {
          setEligible(status.eligible);
        }
      } catch {
        if (!cancelled) {
          setEligible(false);
        }
      }
    };
    void run();
    return () => {
      cancelled = true;
    };
  }, []);

  return eligible;
}
