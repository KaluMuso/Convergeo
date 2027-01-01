"use client";

import { createContext, useContext, useEffect, type ReactNode } from "react";

import { DEFAULT_PILOT_HIDE_CONFIG, type PilotHideConfig } from "./pilot-hide-config";

const PilotHideContext = createContext<PilotHideConfig>(DEFAULT_PILOT_HIDE_CONFIG);

export function PilotHideProvider({
  value,
  children,
}: {
  value: PilotHideConfig;
  children: ReactNode;
}) {
  useEffect(() => {
    if (!value.wishlist) return;
    let disposed = false;
    let stop: (() => void) | undefined;
    void import("./engagement-api")
      .then(async ({ watchWishlistSession }) => {
        if (disposed) return;
        stop = await watchWishlistSession();
        if (disposed) stop();
      })
      .catch(() => undefined);
    return () => {
      disposed = true;
      stop?.();
    };
  }, [value.wishlist]);
  return <PilotHideContext.Provider value={value}>{children}</PilotHideContext.Provider>;
}

export function usePilotHideConfig(): PilotHideConfig {
  return useContext(PilotHideContext);
}
