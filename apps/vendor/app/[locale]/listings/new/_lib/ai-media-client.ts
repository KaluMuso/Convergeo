import { createApiClient } from "@vergeo/config";

import { getApiBaseUrl } from "../../../../../lib/api-base-url";

export type AiMediaFeatures = Record<string, boolean>;

export type PhotoDraft = {
  suggestion_id: string | null;
  name: string;
  category: string;
  brand: string;
  spec: Record<string, string>;
  variant_groups: { name: string; values: string[] }[];
};

export type DescriptionDraft = {
  suggestion_id: string | null;
  description: string;
};

export type SignedListingUpload = {
  cloud_name: string;
  api_key: string;
  timestamp: number;
  signature: string;
  folder: string;
  allowed_formats: string;
  max_file_size: number;
};

/** AI listing-media calls (every one is flag-gated and proposal-only on the server). */
export function createAiMediaClient(getToken: () => string | null | Promise<string | null>) {
  const client = createApiClient({ baseUrl: getApiBaseUrl(), getToken });

  return {
    aiMediaFeatures(): Promise<AiMediaFeatures> {
      return client
        .request<{ features: AiMediaFeatures }>("/vendor/ai-media/features")
        .then((response) => response.features)
        .catch(() => ({}));
    },

    signListingUpload(fileSizeBytes: number): Promise<SignedListingUpload> {
      return client.request<SignedListingUpload>("/media/sign", {
        method: "POST",
        body: JSON.stringify({
          resource_kind: "listing",
          file_size_bytes: fileSizeBytes,
        }),
      });
    },

    photoDraft(cloudinaryPublicId: string): Promise<PhotoDraft> {
      return client.request<PhotoDraft>("/vendor/ai-media/photo-listing", {
        method: "POST",
        body: JSON.stringify({ cloudinary_public_id: cloudinaryPublicId }),
      });
    },

    suggestDescription(name: string, brand: string | null): Promise<DescriptionDraft> {
      return client.request<DescriptionDraft>("/vendor/ai-assist/suggest", {
        method: "POST",
        body: JSON.stringify({ kind: "product", name, brand }),
      });
    },

    decideSuggestion(suggestionId: string, decision: "accepted" | "rejected"): Promise<unknown> {
      return client.request(`/vendor/ai-assist/suggestions/${suggestionId}/decision`, {
        method: "POST",
        body: JSON.stringify({ decision }),
      });
    },
  };
}
