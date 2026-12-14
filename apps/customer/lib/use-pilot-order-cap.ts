"use client";

import { useEffect, useState } from "react";

import { fetchStorefrontConfigClient } from "./storefront-config";

/** Memoised per page load via the storefront config client cache. */
export function usePilotOrderCapNgwee(): number | null {
  const [capNgwee, setCapNgwee] = useState<number | null>(null);

  useEffect(() => {
    let active = true;
    void fetchStorefrontConfigClient().then((config) => {
      if (active) {
        setCapNgwee(config.pilotMaxOrderNgwee);
      }
    });
    return () => {
      active = false;
    };
  }, []);

  return capNgwee;
}
