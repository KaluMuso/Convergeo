import { createApiClient } from "@vergeo/config";

import { getApiBaseUrl } from "../../../../../lib/api-base-url";

import type { VendorCommissionOverrideActive } from "./types";

/**
 * TODO(override-api): wire to the real vendor-scoped read once PR #1440 (or follow-up)
 * exposes it. Assumed contract:
 *
 * `GET /vendor/commission-override`
 * - Auth: vendor session (server resolves vendor_id from the token; never accepts another vendor's id).
 * - 200 + body `VendorCommissionOverrideActive` when an override is active now
 *   (`starts_at <= now < ends_at`, not revoked).
 * - 200 + `null` when there is no active override (pending founding, expired, revoked, or none).
 * - Other errors: client falls back to category commission only.
 */
export function createCommissionOverrideClient(
  getToken: () => string | null | Promise<string | null>,
) {
  const client = createApiClient({ baseUrl: getApiBaseUrl(), getToken });

  return {
    getActiveOverride(): Promise<VendorCommissionOverrideActive | null> {
      return client.request<VendorCommissionOverrideActive | null>("/vendor/commission-override");
    },
  };
}
