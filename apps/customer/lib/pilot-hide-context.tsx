"use client";

import { createContext, useContext, type ReactNode } from "react";

import { DEFAULT_PILOT_HIDE_CONFIG, type PilotHideConfig } from "./pilot-hide-config";

const PilotHideContext = createContext<PilotHideConfig>(DEFAULT_PILOT_HIDE_CONFIG);

export function PilotHideProvider({
  value,
  children,
}: {
  value: PilotHideConfig;
  children: ReactNode;
}) {
  return <PilotHideContext.Provider value={value}>{children}</PilotHideContext.Provider>;
}

export function usePilotHideConfig(): PilotHideConfig {
  return useContext(PilotHideContext);
}
