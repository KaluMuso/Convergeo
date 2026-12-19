"use client";

import { createContext, useContext } from "react";

const VendorTypeViewsContext = createContext(false);

export function VendorTypeViewsProvider({
  enabled,
  children,
}: {
  enabled: boolean;
  children: React.ReactNode;
}) {
  return (
    <VendorTypeViewsContext.Provider value={enabled}>{children}</VendorTypeViewsContext.Provider>
  );
}

export function useVendorTypeViewsFlag(): boolean {
  return useContext(VendorTypeViewsContext);
}
