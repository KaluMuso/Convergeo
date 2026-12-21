import { absoluteApiUrl } from "../../../../../lib/api-base-url";

import type { ListingCondition } from "../../_components/pdp/condition-badge";
import type { SaleUnit } from "../../_components/sale-quantity";

/** Mirrors `GET /supplies` (flag `wholesale_buyer`). Prices are integer ngwee. */
export type SupplyTier = { min_qty: number; price_ngwee: number };

export type SupplyItem = {
  id: string;
  title: string;
  vendor_name: string;
  vendor_slug: string | null;
  image_public_ids: string[];
  moq: number;
  base_price_ngwee: number;
  best_price_ngwee: number;
  tiers: SupplyTier[];
  sale_unit: SaleUnit;
  in_stock: boolean;
};

export type SuppliesList = { items: SupplyItem[]; total: number; next_cursor: string | null };

export type SupplyDetail = SupplyItem & {
  can_buy: boolean;
  buyer_status: "pending" | "verified" | "rejected" | "suspended" | null;
  condition: ListingCondition;
  product_class: "A" | "B" | "C" | "D" | "E";
  stock_mode: "tracked" | "always_available";
  stock_qty: number | null;
  unit_step_milli: number;
  min_steps: number;
  lead_time_days: number | null;
  vendor_capacity_per_week: number | null;
};

/** `disabled` = flag off (API answers 404 feature_disabled) — render notFound. */
export type SuppliesFetch<T> =
  { kind: "ok"; data: T } | { kind: "not_found" } | { kind: "unavailable" };

async function getJson<T>(path: string, init: RequestInit): Promise<SuppliesFetch<T>> {
  const url = absoluteApiUrl(path);
  if (!url) return { kind: "unavailable" };
  try {
    const response = await fetch(url, init);
    if (response.status === 404) return { kind: "not_found" };
    if (!response.ok) return { kind: "unavailable" };
    return { kind: "ok", data: (await response.json()) as T };
  } catch {
    return { kind: "unavailable" };
  }
}

export function fetchSupplies(cursor: number): Promise<SuppliesFetch<SuppliesList>> {
  return getJson<SuppliesList>(`/supplies?cursor=${cursor}`, { next: { revalidate: 30 } });
}

/** Identity-dependent (`can_buy`): never put in a shared cache. */
export function fetchSupply(
  id: string,
  accessToken: string | null,
): Promise<SuppliesFetch<SupplyDetail>> {
  return getJson<SupplyDetail>(`/supplies/${encodeURIComponent(id)}`, {
    cache: "no-store",
    ...(accessToken ? { headers: { Authorization: `Bearer ${accessToken}` } } : {}),
  });
}
