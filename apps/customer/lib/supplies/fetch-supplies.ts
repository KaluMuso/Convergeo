import { absoluteApiUrl } from "../api-base-url";

import type { PriceTierRow } from "@vergeo/types";

export type SuppliesSearchRow = {
  id: string;
  title: string;
  slug: string | null;
  basePriceNgwee: number;
  moq: number;
  priceTiers: PriceTierRow[];
};

type SearchHit = {
  entity_kind: string;
  entity_id: string;
  title: string;
  slug: string | null;
  price_min_ngwee: number | null;
};

type SearchResponse = {
  results: SearchHit[];
};

/**
 * Verified-business supplies discovery via ``GET /search?kind=supplies``.
 * The search router passes ``include_wholesale`` only when the caller is eligible.
 * Tier rows fall back to a single band at the search min price until listing
 * detail APIs expose ``price_tiers`` on customer paths.
 */
export async function fetchSuppliesRows(
  accessToken: string,
  query = "supply",
): Promise<SuppliesSearchRow[]> {
  const params = new URLSearchParams({
    q: query,
    kind: "supplies",
    page_size: "48",
  });
  const url = absoluteApiUrl(`/search?${params.toString()}`);
  if (!url) {
    return [];
  }

  try {
    const response = await fetch(url, {
      headers: { Authorization: `Bearer ${accessToken}` },
      cache: "no-store",
    });
    if (!response.ok) {
      return [];
    }
    const body = (await response.json()) as SearchResponse;
    return body.results
      .filter((hit) => hit.entity_kind === "listing")
      .map((hit) => {
        const base = hit.price_min_ngwee ?? 0;
        const tiers: PriceTierRow[] = base > 0 ? [{ min_qty: 1, price_ngwee: base }] : [];
        return {
          id: hit.entity_id,
          title: hit.title,
          slug: hit.slug,
          basePriceNgwee: base,
          moq: 1,
          priceTiers: tiers,
        };
      });
  } catch {
    return [];
  }
}

export function mergeSuppliesTiers(
  row: SuppliesSearchRow,
  enrichment: { moq?: number; priceTiers?: PriceTierRow[] },
): SuppliesSearchRow {
  return {
    ...row,
    moq: enrichment.moq ?? row.moq,
    priceTiers:
      enrichment.priceTiers && enrichment.priceTiers.length > 0
        ? enrichment.priceTiers
        : row.priceTiers,
  };
}
