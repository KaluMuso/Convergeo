import { configApi } from "./api";

export type AiStatus = { enabled: boolean };

export type ImageOption = {
  public_id: string;
  session_id: string;
  option_index: number;
};

export type SuggestCopyResult = { title: string; description: string };

export type TranslateCopyResult = {
  banner_title_i18n: Record<string, string>;
  banner_description_i18n: Record<string, string>;
  banner_title_native_review: Record<string, string>;
  banner_description_native_review: Record<string, string>;
};

export function fetchAiStatus(): Promise<AiStatus> {
  return configApi.request<AiStatus>("/admin/config/categories/ai/status");
}

export function generateImages(
  categoryId: string,
  body: { kind: "icon" | "banner"; category_name: string; parent_name: string | null },
): Promise<{ options: ImageOption[]; session_id: string }> {
  return configApi.request(`/admin/config/categories/ai/${categoryId}/generate-images`, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function adoptImage(
  categoryId: string,
  body: {
    kind: "icon" | "banner";
    session_id: string;
    chosen_public_id: string;
    other_public_ids: string[];
  },
): Promise<{ public_id: string }> {
  return configApi.request(`/admin/config/categories/ai/${categoryId}/adopt-image`, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function suggestCopy(
  categoryId: string,
  body: { category_name: string; parent_name: string | null },
): Promise<SuggestCopyResult> {
  return configApi.request(`/admin/config/categories/ai/${categoryId}/suggest-copy`, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function translateCopy(
  categoryId: string,
  body: { title_en: string; description_en: string },
): Promise<TranslateCopyResult> {
  return configApi.request(`/admin/config/categories/ai/${categoryId}/translate-copy`, {
    method: "POST",
    body: JSON.stringify(body),
  });
}
