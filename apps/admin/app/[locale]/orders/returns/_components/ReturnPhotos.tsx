"use client";

import { useTranslations } from "next-intl";
import { useState } from "react";

import { ordersApi } from "../../_components/api";

type Photo = { path: string; signed_url: string | null };

/** The buyer's photos. Links last five minutes, so they are fetched when asked for. */
export function ReturnPhotos({ returnId, count }: { returnId: string; count: number }) {
  const t = useTranslations("admin.boards.views.returnsInProgress.photos");
  const [photos, setPhotos] = useState<Photo[] | null>(null);
  const [state, setState] = useState<"idle" | "loading" | "error">("idle");

  if (count === 0) return <p className="w-full text-xs text-muted">{t("none")}</p>;

  async function load() {
    setState("loading");
    try {
      const payload = await ordersApi.request<{ photos: Photo[] }>(
        `/admin/boards/returns/${returnId}/photos`,
      );
      setPhotos(payload.photos);
      setState("idle");
    } catch {
      setState("error");
    }
  }

  return (
    <div className="w-full space-y-2">
      <button
        type="button"
        disabled={state === "loading"}
        onClick={() => void load()}
        className="inline-flex min-h-11 items-center rounded-md border border-border px-4 text-sm disabled:opacity-60"
      >
        {state === "loading" ? t("loading") : photos ? t("refresh") : t("show", { count })}
      </button>
      {state === "error" ? (
        <p role="alert" className="text-sm text-danger">
          {t("error")}
        </p>
      ) : null}
      {photos ? (
        <ul className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          {photos.map((photo, index) => (
            <li key={photo.path}>
              {photo.signed_url ? (
                <a href={photo.signed_url} target="_blank" rel="noopener noreferrer">
                  <img
                    src={photo.signed_url}
                    alt={t("alt", { number: index + 1 })}
                    className="h-40 w-full rounded-md border border-border object-cover"
                  />
                </a>
              ) : (
                <p className="text-sm text-muted">{t("unavailable")}</p>
              )}
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
