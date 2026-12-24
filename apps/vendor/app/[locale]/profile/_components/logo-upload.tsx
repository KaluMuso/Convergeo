"use client";

import { createApiClient } from "@vergeo/config";
import { emitToastKey, notify } from "@vergeo/ui/src/toast";
import { VendorLogo } from "@vergeo/ui/src/vendor-logo";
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

type LogoUploadProps = {
  logoUrl: string | null;
  /** Shop name, for the initials fallback in the preview. */
  shopName?: string;
  disabled: boolean;
  getToken: () => string | null | Promise<string | null>;
  onUploaded: (secureUrl: string) => void;
};

export function LogoUpload({
  logoUrl,
  shopName = "",
  disabled,
  getToken,
  onUploaded,
}: LogoUploadProps) {
  const t = useTranslations("vendor");
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState<File | null>(null);
  const [previewMode, setPreviewMode] = useState<"fit" | "fill">("fit");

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
        setError(t("profile.logo.uploadFailed"));
        notify.error(t("profile.logo.uploadFailed"));
        return false;
      } finally {
        setUploading(false);
      }
    },
    [apiClient, onUploaded, t],
  );

  return (
    <div className="space-y-3">
      <div className="flex items-center gap-4">
        {previewMode === "fit" ? (
          <VendorLogo src={logoUrl} name={shopName} size={80} ring="var(--border)" />
        ) : (
          <div
            data-testid="logo-fill-preview"
            className="flex h-20 w-20 items-center justify-center overflow-hidden rounded-full border-[3px] border-border bg-surface"
          >
            {logoUrl ? (
              <img
                src={cloudinaryPreviewUrl(logoUrl, 160)}
                alt={t("profile.logo.alt")}
                width={80}
                height={80}
                decoding="async"
                className="h-full w-full object-cover"
              />
            ) : (
              <span className="text-xs text-text-3">{t("profile.logo.empty")}</span>
            )}
          </div>
        )}
        <div className="flex flex-col gap-2">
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
              loadingLabel={t("profile.logo.uploading")}
            >
              {t("profile.logo.upload")}
            </Button>
          </label>
          <p className="text-xs text-text-3">{t("profile.logo.help")}</p>
        </div>
      </div>
      <div className="space-y-1">
        <p className="text-xs font-semibold text-text-2">{t("profile.logo.previewTitle")}</p>
        <div role="group" aria-label={t("profile.logo.previewTitle")} className="flex gap-2">
          {(["fit", "fill"] as const).map((mode) => (
            <button
              key={mode}
              type="button"
              aria-pressed={previewMode === mode}
              onClick={() => setPreviewMode(mode)}
              className={`min-h-11 rounded-pill border px-4 text-sm font-semibold ${
                previewMode === mode
                  ? "border-primary bg-primary-tint text-primary-deep"
                  : "border-border bg-surface text-text-2"
              }`}
            >
              {t(`profile.logo.${mode}`)}
            </button>
          ))}
        </div>
        <p className="text-xs text-text-3">
          {previewMode === "fit" ? t("profile.logo.fitHelp") : t("profile.logo.fillHelp")}
        </p>
        {!logoUrl ? <p className="text-xs text-text-3">{t("profile.logo.initialsHelp")}</p> : null}
        <p className="text-xs text-text-3">{t("profile.logo.sizeGuide")}</p>
      </div>
      {pending ? (
        <ImageCropper
          file={pending}
          kind="logo"
          shopName={shopName}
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
      {uploading ? <Spinner label={t("profile.logo.uploading")} /> : null}
      {error ? <p className="text-sm text-danger">{error}</p> : null}
    </div>
  );
}
