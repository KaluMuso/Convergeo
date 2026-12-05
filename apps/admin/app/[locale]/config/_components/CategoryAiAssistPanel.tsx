"use client";

import { CloudinaryImage } from "@vergeo/ui/src/media/cloudinary-image";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState, type ReactNode } from "react";

import { adminPrimaryButtonSmClass } from "../../_components/admin-primary-button";

import {
  adoptImage,
  fetchAiStatus,
  generateImages,
  suggestCopy,
  translateCopy,
  type ImageOption,
} from "./category-ai-api";

import type { CategoryNode } from "./api";
import type { CategoryPresentationDraft, PresentationLocale } from "./category-presentation-api";

type Props = {
  category: CategoryNode;
  parentName: string | null;
  draft: CategoryPresentationDraft;
  onDraftChange: (next: CategoryPresentationDraft) => void;
  locale: PresentationLocale;
};

export function CategoryAiAssistPanel({
  category,
  parentName,
  draft,
  onDraftChange,
  locale,
}: Props) {
  const t = useTranslations("admin.config.categories.ai");
  const [enabled, setEnabled] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [picker, setPicker] = useState<{
    kind: "icon" | "banner";
    options: ImageOption[];
    sessionId: string;
  } | null>(null);

  useEffect(() => {
    void fetchAiStatus()
      .then((status) => setEnabled(status.enabled))
      .catch(() => setEnabled(false));
  }, []);

  const run = useCallback(
    async (label: string, task: () => Promise<void>) => {
      setBusy(label);
      setError(null);
      try {
        await task();
      } catch {
        setError(t("actionFailed"));
      } finally {
        setBusy(null);
      }
    },
    [t],
  );

  if (!enabled) {
    return null;
  }

  const pickGenerated = async (option: ImageOption) => {
    if (!picker) return;
    const others = picker.options
      .map((item) => item.public_id)
      .filter((id) => id !== option.public_id);
    await adoptImage(category.id, {
      kind: picker.kind,
      session_id: picker.sessionId,
      chosen_public_id: option.public_id,
      other_public_ids: others,
    });
    if (picker.kind === "icon") {
      onDraftChange({ ...draft, icon_public_id: option.public_id });
    } else {
      onDraftChange({ ...draft, banner_public_id: option.public_id });
    }
    setPicker(null);
  };

  return (
    <AiPanelLayout>
      <div className="rounded-md border border-dashed border-border bg-bg p-3">
        <p className="text-xs font-medium text-text">{t("panelTitle")}</p>
        <p className="mb-2 text-xs text-muted">{t("panelHint")}</p>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            className={adminPrimaryButtonSmClass}
            disabled={Boolean(busy)}
            onClick={() =>
              void run("icon", async () => {
                const result = await generateImages(category.id, {
                  kind: "icon",
                  category_name: category.name,
                  parent_name: parentName,
                });
                setPicker({ kind: "icon", options: result.options, sessionId: result.session_id });
              })
            }
          >
            {busy === "icon" ? t("working") : t("generateIcon")}
          </button>
          <button
            type="button"
            className={adminPrimaryButtonSmClass}
            disabled={Boolean(busy)}
            onClick={() =>
              void run("banner", async () => {
                const result = await generateImages(category.id, {
                  kind: "banner",
                  category_name: category.name,
                  parent_name: parentName,
                });
                setPicker({
                  kind: "banner",
                  options: result.options,
                  sessionId: result.session_id,
                });
              })
            }
          >
            {busy === "banner" ? t("working") : t("generateBanner")}
          </button>
          <button
            type="button"
            className={adminPrimaryButtonSmClass}
            disabled={Boolean(busy)}
            onClick={() =>
              void run("suggest", async () => {
                const result = await suggestCopy(category.id, {
                  category_name: category.name,
                  parent_name: parentName,
                });
                onDraftChange({
                  ...draft,
                  banner_title_i18n: { ...draft.banner_title_i18n, en: result.title },
                  banner_description_i18n: {
                    ...draft.banner_description_i18n,
                    en: result.description,
                  },
                });
              })
            }
          >
            {busy === "suggest" ? t("working") : t("suggestCopy")}
          </button>
          <button
            type="button"
            className={adminPrimaryButtonSmClass}
            disabled={Boolean(busy) || !draft.banner_title_i18n.en}
            onClick={() =>
              void run("translate", async () => {
                const titleEn = draft.banner_title_i18n.en ?? "";
                const descEn = draft.banner_description_i18n.en ?? "";
                const result = await translateCopy(category.id, {
                  title_en: titleEn,
                  description_en: descEn,
                });
                onDraftChange({
                  ...draft,
                  banner_title_i18n: { ...draft.banner_title_i18n, ...result.banner_title_i18n },
                  banner_description_i18n: {
                    ...draft.banner_description_i18n,
                    ...result.banner_description_i18n,
                  },
                  banner_title_native_review: {
                    ...draft.banner_title_native_review,
                    ...result.banner_title_native_review,
                  },
                  banner_description_native_review: {
                    ...draft.banner_description_native_review,
                    ...result.banner_description_native_review,
                  },
                });
              })
            }
          >
            {busy === "translate" ? t("working") : t("translate")}
          </button>
        </div>
        {(draft.banner_title_native_review.bem === "draft" ||
          draft.banner_title_native_review.nya === "draft") && (
          <p className="mt-2 text-xs text-amber-700 dark:text-amber-300" role="status">
            {t("needsNativeReview")}
          </p>
        )}
        {error ? (
          <p className="mt-2 text-xs text-danger" role="alert">
            {error}
          </p>
        ) : null}
      </div>
      {picker ? (
        <div
          className="fixed inset-0 z-50 flex items-end justify-center bg-black/50 p-4 sm:items-center"
          role="dialog"
          aria-label={t("pickerTitle")}
        >
          <div className="w-full max-w-lg space-y-3 rounded-lg bg-surface p-4 shadow-lg">
            <p className="text-sm font-semibold text-text">{t("pickerTitle")}</p>
            <ul className="grid gap-3 sm:grid-cols-3">
              {picker.options.map((option) => (
                <li key={option.public_id}>
                  <button
                    type="button"
                    className="block w-full overflow-hidden rounded-md border border-border focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"
                    onClick={() => void pickGenerated(option)}
                  >
                    <CloudinaryImage
                      publicId={option.public_id}
                      alt=""
                      width={picker.kind === "icon" ? 120 : 240}
                      ratio={picker.kind === "icon" ? "1/1" : "3/1"}
                      className="size-full object-cover"
                    />
                  </button>
                </li>
              ))}
            </ul>
            <button
              type="button"
              className="text-sm text-muted underline"
              onClick={() => setPicker(null)}
            >
              {t("pickerCancel")}
            </button>
          </div>
        </div>
      ) : null}
    </AiPanelLayout>
  );
}

function AiPanelLayout({ children }: { children: ReactNode }) {
  return <div className="space-y-2">{children}</div>;
}
