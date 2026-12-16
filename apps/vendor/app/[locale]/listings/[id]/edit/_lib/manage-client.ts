import { createApiClient } from "@vergeo/config";

import { getApiBaseUrl } from "../../../../../../lib/api-base-url";

import type { VariantsPayload } from "../../../_lib/variant-matrix";
import type {
  FulfilmentMode,
  FulfilmentOption,
  ListingCondition,
  ProductClass,
  SaleUnit,
  UsedGrade,
} from "../../../new/_lib/types";

export type StockMode = "tracked" | "always_available";
export type ListingStatus = "draft" | "active" | "paused" | "removed";

export type PriceTier = {
  min_qty: number;
  price_ngwee: number;
};

export type ListingSummary = {
  id: string;
  title: string;
  price_ngwee: number;
  compare_at_ngwee: number | null;
  product_class?: ProductClass;
  sale_unit?: SaleUnit;
  unit_step_milli?: number;
  min_steps?: number;
  condition: ListingCondition;
  defect_notes?: string | null;
  condition_detail?: string | null;
  fulfilment_options?: FulfilmentOption[];
  fulfilment_mode?: FulfilmentMode;
  lead_time_days?: number | null;
  vendor_capacity_per_week?: number | null;
  stock_mode: StockMode;
  stock_qty: number | null;
  wholesale: boolean;
  price_tiers: PriceTier[] | null;
  moq: number;
  returnable: boolean;
  return_window_hours: number | null;
  free_delivery?: boolean;
  weight_grams?: number | null;
  status: ListingStatus | string;
  product_id: string | null;
  product_status?: string | null;
  images?: Array<{
    id: string;
    cloudinary_public_id: string;
    position: number;
  }>;
};

export type ListingUpdatePayload = {
  price_ngwee?: number;
  compare_at_ngwee?: number | null;
  product_class?: ProductClass;
  sale_unit?: SaleUnit;
  unit_step_milli?: number;
  min_steps?: number;
  condition?: ListingCondition;
  defect_notes?: string | null;
  condition_detail?: UsedGrade | null;
  fulfilment_options?: FulfilmentOption[];
  fulfilment_mode?: FulfilmentMode;
  lead_time_days?: number | null;
  vendor_capacity_per_week?: number | null;
  stock_mode?: StockMode;
  stock_qty?: number | null;
  wholesale?: boolean;
  price_tiers?: PriceTier[] | null;
  moq?: number;
  returnable?: boolean;
  return_window_hours?: number | null;
  free_delivery?: boolean;
  weight_grams?: number | null;
  status?: Exclude<ListingStatus, "removed">;
};

export type CartRevalidationSummary = {
  triggered: boolean;
  affected_carts: number;
  has_changes: boolean;
};

export type ListingUpdateResponse = {
  listing: ListingSummary;
  cart_revalidation?: CartRevalidationSummary | null;
};

export type ListingDeleteResponse = {
  listing_id: string;
  deleted: boolean;
  paused_instead: boolean;
  status: string;
  message_key: string;
};

export type StockContext = {
  listing_id: string;
  branch_tracked: boolean;
  /** True when the vendor has at least one active shop location. */
  has_active_location?: boolean;
  stock_qty: number | null;
  stock_mode: StockMode;
  sale_unit: SaleUnit;
  unit_step_milli: number;
  branches: Array<{
    location_id: string;
    label: string | null;
    stock_qty: number;
    active: boolean;
  }>;
};

export type StockAdjustment = {
  operation_id: string;
  location_id: string | null;
  delta: number;
  reason: string;
  sale_unit: SaleUnit;
  unit_step_milli: number;
};

export type StockOutcome = {
  ok: true;
  operation_id: string;
  listing_id: string;
  location_id: string | null;
  old_qty: number;
  new_qty: number;
};

export type ListingVariantsResponse = {
  listing_id: string;
  listing_price_ngwee: number;
  stock_mode: string;
  groups: Array<{
    id: string;
    name: string;
    display: "pill" | "swatch";
    values: Array<{ id: string; label: string; swatch_hex: string | null }>;
  }>;
  variants: Array<{
    id: string;
    options: string[];
    sku: string | null;
    stock_qty: number | null;
    price_ngwee: number | null;
    compare_at_ngwee: number | null;
    image_public_id: string | null;
    status: string;
  }>;
};

export function createManageClient(getToken: () => string | null | Promise<string | null>) {
  const client = createApiClient({ baseUrl: getApiBaseUrl(), getToken });

  return {
    listListings(): Promise<ListingSummary[]> {
      return client.request<ListingSummary[]>("/vendor/listings");
    },

    /** Active listings whose canonical product awaits moderation (home dashboard badge). */
    async countInReview(): Promise<number> {
      const result = await client.request<{ count: number }>("/vendor/listings/in-review-count");
      return result.count;
    },

    getListing(listingId: string): Promise<ListingSummary> {
      return client.request<ListingSummary>(`/vendor/listings/${listingId}`);
    },

    updateListing(
      listingId: string,
      payload: ListingUpdatePayload,
    ): Promise<ListingUpdateResponse> {
      return client.request<ListingUpdateResponse>(`/vendor/listings/${listingId}`, {
        method: "PATCH",
        body: JSON.stringify(payload),
      });
    },

    getStock(listingId: string): Promise<StockContext> {
      return client.request<StockContext>(`/vendor/listings/${listingId}/stock`);
    },

    adjustStock(listingId: string, payload: StockAdjustment): Promise<StockOutcome> {
      return client.request<StockOutcome>(`/vendor/listings/${listingId}/stock`, {
        method: "PATCH",
        body: JSON.stringify(payload),
      });
    },

    pauseListing(listingId: string): Promise<ListingUpdateResponse> {
      return client.request<ListingUpdateResponse>(`/vendor/listings/${listingId}/pause`, {
        method: "POST",
      });
    },

    unpauseListing(listingId: string): Promise<ListingUpdateResponse> {
      return client.request<ListingUpdateResponse>(`/vendor/listings/${listingId}/unpause`, {
        method: "POST",
      });
    },

    getVariants(listingId: string): Promise<ListingVariantsResponse> {
      return client.request<ListingVariantsResponse>(`/vendor/listings/${listingId}/variants`);
    },

    replaceVariants(listingId: string, payload: VariantsPayload): Promise<ListingVariantsResponse> {
      return client.request<ListingVariantsResponse>(`/vendor/listings/${listingId}/variants`, {
        method: "PUT",
        body: JSON.stringify(payload),
      });
    },

    deleteListing(listingId: string): Promise<ListingDeleteResponse> {
      return client.request<ListingDeleteResponse>(`/vendor/listings/${listingId}`, {
        method: "DELETE",
      });
    },
  };
}
