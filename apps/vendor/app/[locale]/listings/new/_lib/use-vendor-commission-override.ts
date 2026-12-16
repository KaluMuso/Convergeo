"use client";

import { useEffect, useMemo, useState } from "react";

import { createCommissionOverrideClient } from "./commission-override-client";

import type { VendorCommissionOverrideActive, VendorCommissionOverrideLoadState } from "./types";

export type VendorCommissionOverrideSnapshot = {
  loadState: VendorCommissionOverrideLoadState;
  active: VendorCommissionOverrideActive | null;
};

export function useVendorCommissionOverride(
  getToken: () => string | null | Promise<string | null>,
): VendorCommissionOverrideSnapshot {
  const client = useMemo(() => createCommissionOverrideClient(getToken), [getToken]);
  const [loadState, setLoadState] = useState<VendorCommissionOverrideLoadState>("idle");
  const [active, setActive] = useState<VendorCommissionOverrideActive | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoadState("loading");
    void client
      .getActiveOverride()
      .then((row) => {
        if (!cancelled) {
          setActive(row);
          setLoadState("ready");
        }
      })
      .catch(() => {
        if (!cancelled) {
          setActive(null);
          setLoadState("error");
        }
      });
    return () => {
      cancelled = true;
    };
  }, [client]);

  return { loadState, active };
}
