import { createApiClient } from "@vergeo/config";

import { getApiBaseUrl } from "../../../lib/api-base-url";
import { createProfileClient } from "../profile/_lib/profile-client";

import type { ListingSummary } from "../listings/[id]/edit/_lib/manage-client";

export function listingWork(
  rows: Pick<ListingSummary, "status" | "stock_mode" | "stock_qty" | "images">[],
) {
  const live = rows.filter((row) => row.status === "active");
  return {
    drafts: rows.filter((row) => row.status === "draft").length,
    photos: live.filter((row) => row.images?.length === 0).length,
    lowStock: live.filter(
      (row) => row.stock_mode === "tracked" && row.stock_qty != null && row.stock_qty <= 3,
    ).length,
  };
}

type Licence = {
  status: string;
  expires_on: string;
  regulator: string;
  id: string;
};

export function expiringLicences(items: Licence[], now = Date.now()) {
  // Lusaka is UTC+2 year round. Expiry is a calendar date, inclusive.
  const day = 86400000;
  const today = Math.floor((now + 7200000) / day);
  return items.filter((item) => {
    const left = Date.parse(item.expires_on) / day - today;
    return item.status === "verified" && left >= 0 && left <= 30;
  });
}

export async function loadLicences(getToken: () => string | null) {
  const client = createApiClient({ baseUrl: getApiBaseUrl(), getToken });
  const data = await client.request<{ items: Licence[] }>("/vendor/licences");
  return expiringLicences(data.items);
}

export async function loadHomeWork(
  getToken: () => string | null,
  gates: { questions: boolean; returns: boolean; profile: boolean },
) {
  const client = createApiClient({ baseUrl: getApiBaseUrl(), getToken });
  const [returns, questions, licences, profile] = await Promise.allSettled([
    gates.returns ? client.request<unknown[]>("/returns/vendor").then((rows) => rows.length) : 0,
    gates.questions
      ? client.request<unknown[]>("/vendor/product-questions").then((rows) => rows.length)
      : 0,
    loadLicences(getToken).then((rows) => rows.length),
    gates.profile
      ? createProfileClient(getToken)
          .getProfile()
          .then((row) => ({
            missingDetails: !row.completeness.hours || !row.landmark?.trim(),
            complete: row.completeness_score >= 100,
          }))
      : null,
  ]);
  const shop = profile.status === "fulfilled" ? profile.value : null;
  return {
    returns: returns.status === "fulfilled" ? returns.value : 0,
    questions: questions.status === "fulfilled" ? questions.value : 0,
    licences: licences.status === "fulfilled" ? licences.value : 0,
    profile: shop?.missingDetails ?? false,
    profileComplete: shop?.complete,
    incomplete: [returns, questions, licences, profile].some(
      (result) => result.status === "rejected",
    ),
  };
}
