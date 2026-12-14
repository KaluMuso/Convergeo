import { createApiClient } from "@vergeo/config";

import { getApiBaseUrl } from "../api-base-url";

import type {
  CustomerClipConsentBody,
  CustomerClipCreateBody,
  CustomerClipEligibility,
  CustomerClipFeedPage,
  CustomerClipMineList,
  CustomerClipReportBody,
  SignedCustomerClipUpload,
} from "./types";

/**
 * Customer clips HTTP client — §10 API surface.
 * TODO(clips-api): endpoints ship in clips-customer-api; until then callers see 404/network errors and render empty/error UI.
 */
export function createCustomerClipsClient(getToken: () => string | null | Promise<string | null>) {
  const client = createApiClient({ baseUrl: getApiBaseUrl(), getToken });

  return {
    eligibility(): Promise<CustomerClipEligibility> {
      return client.request<CustomerClipEligibility>("/customer-clips/eligibility");
    },

    consent(
      body: CustomerClipConsentBody,
    ): Promise<{ guidelines_version: string; accepted_at: string }> {
      return client.request("/customer-clips/consent", {
        method: "POST",
        body: JSON.stringify(body),
      });
    },

    create(body: CustomerClipCreateBody): Promise<SignedCustomerClipUpload> {
      return client.request<SignedCustomerClipUpload>("/customer-clips", {
        method: "POST",
        body: JSON.stringify(body),
      });
    },

    listMine(): Promise<CustomerClipMineList> {
      return client.request<CustomerClipMineList>("/customer-clips/mine");
    },

    withdraw(clipId: string): Promise<void> {
      return client.request<void>(`/customer-clips/${encodeURIComponent(clipId)}`, {
        method: "DELETE",
      });
    },

    feed(cursor?: string | null): Promise<CustomerClipFeedPage> {
      const query = cursor ? `?cursor=${encodeURIComponent(cursor)}` : "";
      return client.request<CustomerClipFeedPage>(`/customer-clips${query}`);
    },

    report(clipId: string, body: CustomerClipReportBody): Promise<{ report_id: string }> {
      return client.request(`/customer-clips/${encodeURIComponent(clipId)}/report`, {
        method: "POST",
        body: JSON.stringify(body),
      });
    },
  };
}
