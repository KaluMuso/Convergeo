import { createApiClient } from "@vergeo/config";

import { getApiBaseUrl } from "./api-base-url";

export type VendorNotificationPrefs = {
  whatsapp: boolean;
  sms: boolean;
  email: boolean;
};

export type VendorPreferencesResponse = {
  notif_prefs: VendorNotificationPrefs;
  whatsapp_opt_in_at?: string | null;
};

export function resolveVendorWhatsappPreference(response: VendorPreferencesResponse): boolean {
  if (response.whatsapp_opt_in_at === undefined) {
    return response.notif_prefs.whatsapp;
  }
  return Boolean(response.whatsapp_opt_in_at) && response.notif_prefs.whatsapp;
}

export function createAccountPreferencesClient(
  getToken: () => string | null | Promise<string | null>,
) {
  const client = createApiClient({ baseUrl: getApiBaseUrl(), getToken });

  return {
    getPreferences: () => client.request<VendorPreferencesResponse>("/account/preferences"),
    patchPreferences: (body: Partial<VendorNotificationPrefs>) =>
      client.request<VendorPreferencesResponse>("/account/preferences", {
        method: "PATCH",
        body: JSON.stringify(body),
      }),
  };
}
