"use client";

import { createContext, useContext } from "react";

import type { BusinessType } from "../_lib/business-type";

const BusinessTypeContext = createContext<BusinessType | null>(null);

/** Server-resolved business type; null while flag `vendor_business_types` is OFF. */
export const BusinessTypeProvider = BusinessTypeContext.Provider;

export function useBusinessType(): BusinessType | null {
  return useContext(BusinessTypeContext);
}
