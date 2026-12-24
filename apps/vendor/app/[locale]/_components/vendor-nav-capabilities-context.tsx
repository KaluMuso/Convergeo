"use client";

import { createContext, useContext } from "react";

import type { VendorNavCapabilities } from "../../../lib/nav-capabilities";

const VendorNavCapabilitiesContext = createContext<VendorNavCapabilities | null>(null);

export function VendorNavCapabilitiesProvider({
  capabilities,
  children,
}: {
  capabilities: VendorNavCapabilities;
  children: React.ReactNode;
}) {
  return (
    <VendorNavCapabilitiesContext.Provider value={capabilities}>
      {children}
    </VendorNavCapabilitiesContext.Provider>
  );
}

/** Server-resolved nav gates (services_live, events_live, …) for client views. */
export function useVendorNavCapabilities(): VendorNavCapabilities {
  const value = useContext(VendorNavCapabilitiesContext);
  if (!value) {
    throw new Error("useVendorNavCapabilities must be used within VendorNavCapabilitiesProvider");
  }
  return value;
}
