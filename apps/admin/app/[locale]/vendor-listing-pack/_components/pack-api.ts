"use client";

import { ApiError, createApiClient } from "@vergeo/config";

import { getBrowserAccessToken } from "../../../../lib/access-token";
import { getApiBaseUrl } from "../../../../lib/api-base-url";

// TODO(pack-api): Paths and shapes match PR #1419 (`admin_vendor_pack.py`) until merged to master.

export const packApi = createApiClient({
  baseUrl: getApiBaseUrl(),
  getToken: getBrowserAccessToken,
});

export type PackRowResult = {
  row: number;
  sku: string | null;
  ok: boolean;
  errors: string[];
  listing_id?: string | null;
  photos_attached?: number;
};

/** TODO(pack-api): `VendorPackResponse` from PR #1419. */
export type VendorPackResponse = {
  vendor_id: string;
  applied: boolean;
  total: number;
  ok: number;
  rejected: number;
  rows: PackRowResult[];
};

export type VendorPackRequest = {
  rows: Record<string, string>[];
};

export type PackVendorOption = {
  vendor_id: string;
  display_name: string;
  slug: string;
  vendor_status: string;
};

export type CatalogVendorRow = {
  id: string;
  label: string;
  status: string;
  href: string;
};

function slugFromVendorHref(href: string): string {
  const prefix = "/v/";
  return href.startsWith(prefix) ? href.slice(prefix.length) : "";
}

export type KycQueueVendorRow = {
  vendor_id: string;
  display_name: string;
  slug: string;
  vendor_status: string;
};

export function isPackVendorSelectable(status: string): boolean {
  const normalized = status.trim().toLowerCase();
  return normalized === "active" || normalized === "pending_kyc";
}

export function isLiveListingBlocked(errors: readonly string[]): boolean {
  return errors.some(
    (error) =>
      error.includes("already exists as a") && !error.toLowerCase().includes("draft listing"),
  );
}

export function cloudinaryFolderPrefixHint(): string {
  return process.env.NEXT_PUBLIC_CLOUDINARY_FOLDER_PREFIX?.trim().replace(/\/+$/, "") || "staging";
}

export async function downloadListingTemplateCsv(): Promise<string> {
  const baseUrl = getApiBaseUrl().replace(/\/$/, "");
  const token = await getBrowserAccessToken();
  const headers = new Headers({ Accept: "text/csv" });
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  const response = await fetch(`${baseUrl}/listings/import/template`, { headers });
  if (!response.ok) {
    throw new ApiError("template_failed", "Template request failed", { status: response.status });
  }
  return response.text();
}

async function postPack(
  vendorId: string,
  pathSuffix: "preview" | "apply",
  rows: Record<string, string>[],
): Promise<VendorPackResponse> {
  const body: VendorPackRequest = { rows };
  const path =
    pathSuffix === "preview"
      ? `/admin/vendors/${vendorId}/listing-pack/preview`
      : `/admin/vendors/${vendorId}/listing-pack`;
  return packApi.request<VendorPackResponse>(path, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function previewVendorListingPack(
  vendorId: string,
  rows: Record<string, string>[],
): Promise<VendorPackResponse> {
  return postPack(vendorId, "preview", rows);
}

export function applyVendorListingPack(
  vendorId: string,
  rows: Record<string, string>[],
): Promise<VendorPackResponse> {
  return postPack(vendorId, "apply", rows);
}

export async function searchPackVendors(query: string): Promise<PackVendorOption[]> {
  const params = new URLSearchParams();
  if (query.trim()) {
    params.set("q", query.trim());
  }
  const suffix = params.toString();
  const rows = await packApi.request<CatalogVendorRow[]>(
    `/admin/catalog/vendors${suffix ? `?${suffix}` : ""}`,
  );
  return rows.map((row) => ({
    vendor_id: row.id,
    display_name: row.label,
    slug: slugFromVendorHref(row.href) || row.id,
    vendor_status: row.status,
  }));
}

export async function loadPendingKycPackVendors(): Promise<PackVendorOption[]> {
  const rows = await packApi.request<KycQueueVendorRow[]>("/admin/vendors?status=pending");
  return rows.map((row) => ({
    vendor_id: String(row.vendor_id),
    display_name: row.display_name,
    slug: row.slug,
    vendor_status: row.vendor_status,
  }));
}
