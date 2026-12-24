"use client";

import { createApiClient } from "@vergeo/config";
import { emitToastKey, notify } from "@vergeo/ui/src/toast";
import { useTranslations } from "next-intl";
import { useCallback, useMemo, useRef, useState } from "react";

import { getApiBaseUrl } from "../../../../lib/api-base-url";
import { cloudinaryPreviewUrl } from "../../../../lib/cloudinary-preview";
import {
  downscaleImageFile,
  uploadToCloudinaryWithProgress,
} from "../../listings/_components/image-manager";
import { Button, Spinner } from "../../listings/new/_lib/ui";

import { ImageCropper } from "./image-cropper";

type SignUploadResponse = {
  cloud_name: string;
  api_key: string;
  timestamp: number;
  signature: string;
  folder: string;
  allowed_formats: string;
  max_file_size: number;
};

type CoverUploadProps = {
  coverUrl: string | null;
  disabled: boolean;
  getToken: () => string | null | Promise<string | null>;
  onUploaded: (secureUrl: string) => void;
  onRemove: () => void;
};

export function CoverUpload({
  coverUrl,
  disabled,
  getToken,
  onUploaded,
  onRemove,
}: CoverUploadProps) {
  const t = useTranslations("vendor");
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState<File | null>(null);

  const apiClient = useMemo(
    () =>
      createApiClient({
        baseUrl: getApiBaseUrl(),
        getToken,
      }),
    [getToken],
  );

  const handleFile = useCallback(
    async (file: File): Promise<boolean> => {
      setUploading(true);
      setError(null);
      try {
        const prepared = await downscaleImageFile(file);
        const signed = await apiClient.request<SignUploadResponse>("/media/sign", {
          method: "POST",
          body: JSON.stringify({
            resource_kind: "listing",
            file_size_bytes: prepared.size,
          }),
        });
        const uploaded = await uploadToCloudinaryWithProgress(prepared, signed, () => undefined);
        const secureUrl = uploaded.secure_url;
        if (!secureUrl) {
          throw new Error("missing secure_url");
        }
        onUploaded(secureUrl);
        emitToastKey("uploaded", { type: "success" });
        return true;
      } catch {
        setError(t("profile.cover.uploadFailed"));
        notify.error(t("profile.cover.uploadFailed"));
        return false;
      } finally {
        setUploading(false);
      }
    },
    [apiClient, onUploaded, t],
  );

  return (
    <div className="space-y-3">
      <div className="relative flex h-28 w-full items-center justify-center overflow-hidden rounded-xl border border-border bg-bg-2 sm:h-36">
        {coverUrl ? (
          <img
            src={cloudinaryPreviewUrl(coverUrl, 800)}
            alt={t("profile.cover.alt")}
            decoding="async"
            className="h-full w-full object-cover"
          />
        ) : (
          <span className="text-xs text-text-3">{t("profile.cover.empty")}</span>
        )}
        {/* Safe zone: keep text and faces in the centre 60% (edges crop on small screens). */}
        <div
          aria-hidden
          data-testid="cover-safe-zone"
          className="pointer-events-none absolute inset-y-[10%] left-[20%] right-[20%] rounded-md border-2 border-dashed border-white/90 shadow-[0_0_0_1px_rgba(0,0,0,0.35)]"
        >
          <span className="absolute left-1 top-1 rounded bg-black/60 px-1 text-xs font-semibold text-white">
            {t("profile.cover.safeZone")}
          </span>
        </div>
      </div>
      <p className="text-xs text-text-3">{t("profile.cover.safeZoneHelp")}</p>
      <div className="flex flex-wrap items-center gap-2">
        <label className="inline-flex cursor-pointer">
          <input
            ref={fileInputRef}
            type="file"
            accept="image/*"
            className="sr-only"
            disabled={disabled || uploading}
            onChange={(event) => {
              const picked = event.target.files?.[0];
              event.target.value = "";
              if (picked) {
                setError(null);
                setPending(picked);
              }
            }}
          />
          <Button
            type="button"
            onClick={() => fileInputRef.current?.click()}
            variant="secondary"
            disabled={disabled || uploading}
            loading={uploading}
            loadingLabel={t("profile.cover.uploading")}
          >
            {t("profile.cover.upload")}
          </Button>
        </label>
        {coverUrl ? (
          <Button
            type="button"
            variant="ghost"
            disabled={disabled || uploading}
            loadingLabel={t("profile.cover.remove")}
            onClick={onRemove}
          >
            {t("profile.cover.remove")}
          </Button>
        ) : null}
      </div>
      <p className="text-xs text-text-3">{t("profile.cover.help")}</p>
      {pending ? (
        <ImageCropper
          file={pending}
          kind="cover"
          busy={uploading}
          onCancel={() => setPending(null)}
          error={error}
          onConfirm={(cropped) => {
            void handleFile(cropped).then((ok) => {
              if (ok) setPending(null);
            });
          }}
        />
      ) : null}
      {uploading ? <Spinner label={t("profile.cover.uploading")} /> : null}
      {error ? <p className="text-sm text-danger">{error}</p> : null}
    </div>
  );
}
