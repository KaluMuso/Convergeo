"use client";

import { ApiError, apiErrorMessages, apiErrorSentence, createApiClient } from "@vergeo/config";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { CloudinaryImage } from "../../../../../../packages/ui/src/media/cloudinary-image";
import { UploadDropzone } from "../../../../../../packages/ui/src/media/upload-dropzone";
import { getApiBaseUrl } from "../../../../lib/api-base-url";
import {
  type ListingImageValidationProblem,
  validateListingImageFile,
} from "../_lib/listing-image-validate";
import { NormalizeError, normalizeListingImage } from "../_lib/normalize-listing-image";
import { createAiMediaClient } from "../new/_lib/ai-media-client";

import { IllustrationPanel } from "./illustration-panel";
import { ListingPhotoGuidance } from "./listing-photo-guidance";

export const MAX_LISTING_IMAGES = 8;
export const DOWNSCALE_MAX_EDGE = 1600;
export const DOWNSCALE_QUALITY = 0.85;
const MAX_UPLOAD_RETRIES = 3;

export type ListingImageRecord = {
  id: string;
  cloudinary_public_id: string;
  position: number;
};

type SignUploadResponse = {
  cloud_name: string;
  api_key: string;
  timestamp: number;
  signature: string;
  folder: string;
  allowed_formats: string;
  max_file_size: number;
};

type CloudinaryUploadResponse = {
  public_id: string;
  secure_url?: string;
};

export type DedupCheckResponse = {
  enabled: boolean;
  match: "none" | "listing" | "own" | "canonical";
  cloudinary_public_id: string | null;
};

function blobBytes(blob: Blob): Promise<ArrayBuffer> {
  if (typeof blob.arrayBuffer === "function") return blob.arrayBuffer();
  // Older WebViews: FileReader is universally available.
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result as ArrayBuffer);
    reader.onerror = () => reject(reader.error ?? new Error("read_failed"));
    reader.readAsArrayBuffer(blob);
  });
}

/** sha256 of the exact bytes we would upload (lowercase hex), or null if unavailable. */
export async function sha256Hex(blob: Blob): Promise<string | null> {
  const subtle = globalThis.crypto?.subtle;
  if (!subtle) return null;
  try {
    const digest = await subtle.digest("SHA-256", new Uint8Array(await blobBytes(blob)));
    return Array.from(new Uint8Array(digest), (byte) => byte.toString(16).padStart(2, "0")).join(
      "",
    );
  } catch {
    return null;
  }
}

export type ImageManagerProps = {
  listingId: string;
  images: ListingImageRecord[];
  getToken: () => string | null | Promise<string | null>;
  onImagesChange?: (images: ListingImageRecord[]) => void;
  minimumImages?: number;
};

type PendingUpload = {
  key: string;
  file: File;
  progress: number;
  error: string | null;
};

export function wouldExceedImageCap(currentCount: number, incomingCount: number): boolean {
  return currentCount + incomingCount > MAX_LISTING_IMAGES;
}

export function wouldDropBelowImageMinimum(
  currentCount: number,
  removingCount: number,
  minimumImages: number,
): boolean {
  return currentCount - removingCount < minimumImages;
}

export async function downscaleImageFile(
  file: File,
  options: { maxEdge?: number; quality?: number; mimeType?: string } = {},
): Promise<File> {
  const maxEdge = options.maxEdge ?? DOWNSCALE_MAX_EDGE;
  const quality = options.quality ?? DOWNSCALE_QUALITY;
  const mimeType = options.mimeType ?? "image/jpeg";

  if (!file.type.startsWith("image/")) {
    return file;
  }

  const bitmap = await createImageBitmap(file);
  const longestEdge = Math.max(bitmap.width, bitmap.height);
  if (longestEdge <= maxEdge && file.size <= 2_000_000) {
    bitmap.close();
    return file;
  }

  const scale = Math.min(1, maxEdge / longestEdge);
  const width = Math.max(1, Math.round(bitmap.width * scale));
  const height = Math.max(1, Math.round(bitmap.height * scale));

  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const context = canvas.getContext("2d");
  if (!context) {
    bitmap.close();
    return file;
  }

  context.drawImage(bitmap, 0, 0, width, height);
  bitmap.close();

  const blob = await new Promise<Blob | null>((resolve) => {
    canvas.toBlob(resolve, mimeType, quality);
  });
  if (!blob) {
    return file;
  }

  const baseName = file.name.replace(/\.[^.]+$/, "") || "listing-image";
  return new File([blob], `${baseName}.jpg`, {
    type: mimeType,
    lastModified: Date.now(),
  });
}

export async function uploadToCloudinaryWithProgress(
  file: Blob,
  signed: SignUploadResponse,
  onProgress: (progress: number) => void,
): Promise<CloudinaryUploadResponse> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `https://api.cloudinary.com/v1_1/${signed.cloud_name}/image/upload`);

    xhr.upload.onprogress = (event) => {
      if (!event.lengthComputable) {
        return;
      }
      onProgress(Math.round((event.loaded / event.total) * 100));
    };

    xhr.onload = () => {
      if (xhr.status < 200 || xhr.status >= 300) {
        reject(new Error("Cloudinary upload failed"));
        return;
      }
      try {
        const payload = JSON.parse(xhr.responseText) as CloudinaryUploadResponse;
        if (!payload.public_id) {
          reject(new Error("Cloudinary response missing public_id"));
          return;
        }
        resolve(payload);
      } catch {
        reject(new Error("Invalid Cloudinary response"));
      }
    };

    xhr.onerror = () => {
      reject(new Error("Network error during Cloudinary upload"));
    };

    const formData = new FormData();
    formData.append("file", file);
    formData.append("api_key", signed.api_key);
    formData.append("timestamp", String(signed.timestamp));
    formData.append("signature", signed.signature);
    formData.append("folder", signed.folder);
    formData.append("allowed_formats", signed.allowed_formats);
    formData.append("max_file_size", String(signed.max_file_size));
    xhr.send(formData);
  });
}

export async function uploadWithRetry(
  file: Blob,
  signed: SignUploadResponse,
  onProgress: (progress: number) => void,
  maxAttempts: number = MAX_UPLOAD_RETRIES,
): Promise<CloudinaryUploadResponse> {
  let lastError: Error | null = null;
  for (let attempt = 1; attempt <= maxAttempts; attempt += 1) {
    try {
      return await uploadToCloudinaryWithProgress(file, signed, onProgress);
    } catch (error) {
      lastError = error instanceof Error ? error : new Error("Upload failed");
      if (attempt < maxAttempts) {
        onProgress(0);
      }
    }
  }
  throw lastError ?? new Error("Upload failed");
}

type Translate = ReturnType<typeof useTranslations<"vendor">>;

/** AI illustrations carry this folder in their Cloudinary id (set by the server). */
const isIllustrationId = (publicId: string): boolean => `/${publicId}`.includes("/illustration/");

/** An illustration may never become the first (main) image. */
const illustrationWouldLead = (ordered: ListingImageRecord[]): boolean => {
  const first = ordered[0];
  return first !== undefined && isIllustrationId(first.cloudinary_public_id);
};

/** Plan photo cap / duplicate refusals get a friendly message, not "upload failed". */
export function imageErrorNotice(error: unknown, t: Translate): string | null {
  if (!(error instanceof ApiError)) return null;
  if (error.code === "duplicate_image") return t("listings.images.duplicate");
  if (error.code === "illustration_not_a_photo") return t("listings.images.illustration.notAPhoto");
  if (error.code !== "image_limit_reached") return null;
  const max = typeof error.details.max_images === "number" ? error.details.max_images : null;
  if (error.details.upgrade_available === true && max !== null) {
    return t("plans.photoLimitReached", { max });
  }
  return t("listings.images.limit_reached");
}

function listingClientErrorMessage(problem: ListingImageValidationProblem, t: Translate): string {
  const key = `listings.images.errors.${problem}` as const;
  return t(key);
}

function uploadErrorDetail(
  caught: unknown,
  fileName: string,
  t: Translate,
  tCommon: (key: string) => string,
): string {
  const limitNotice = imageErrorNotice(caught, t);
  if (limitNotice) {
    return limitNotice;
  }
  if (caught instanceof ApiError) {
    if (caught.code === "file_too_large") {
      return listingClientErrorMessage("too_large", t);
    }
    // Never show the raw API message: use the shared plain-language map, else a generic line.
    const sentence = apiErrorSentence(
      caught,
      apiErrorMessages((key) => tCommon(key)),
    );
    return sentence ?? t("listings.images.upload_failed");
  }
  return t("listings.images.upload_failed");
}

function sortByPosition(images: ListingImageRecord[]): ListingImageRecord[] {
  return [...images].sort((left, right) => left.position - right.position);
}

type PhotoToolbarAction = "move_up" | "move_down" | "set_cover" | "remove";

type PendingPhotoFocus =
  { kind: "button"; imageId: string; action: PhotoToolbarAction } | { kind: "upload" };

function photoActionSelector(imageId: string, action: PhotoToolbarAction): string {
  return `[data-photo-action="${imageId}:${action}"]`;
}

function listingPhotoPositionLabel(t: Translate, position: number): string {
  return position === 1
    ? t("listings.images.cover_badge")
    : t("listings.images.position_label", { position });
}

function focusListingPhotoUpload(): void {
  const host = document.querySelector('[data-testid="listing-image-manager"]');
  const browse = host?.querySelector<HTMLElement>(
    '[data-testid="upload-dropzone"] button[type="button"]',
  );
  browse?.focus();
}

function photoToolbarActionAvailable(
  action: PhotoToolbarAction,
  indexInList: number,
  totalCount: number,
  minimumImages: number,
): boolean {
  switch (action) {
    case "move_up":
      return indexInList > 0;
    case "move_down":
      return indexInList < totalCount - 1;
    case "set_cover":
      return indexInList > 0;
    case "remove":
      return !wouldDropBelowImageMinimum(totalCount, 1, minimumImages);
    default:
      return false;
  }
}

/** Picks a toolbar button on the same photo that is present and not disabled in the UI. */
export function resolveUsablePhotoButtonFocus(
  imageId: string,
  indexInList: number,
  totalCount: number,
  preferred: PhotoToolbarAction,
  minimumImages = 0,
): PendingPhotoFocus {
  const available = (action: PhotoToolbarAction) =>
    photoToolbarActionAvailable(action, indexInList, totalCount, minimumImages);

  const pick = (action: PhotoToolbarAction): PendingPhotoFocus => ({
    kind: "button",
    imageId,
    action,
  });

  if (available(preferred)) {
    return pick(preferred);
  }
  if (preferred === "move_up" && available("move_down")) {
    return pick("move_down");
  }
  if (preferred === "move_down" && available("move_up")) {
    return pick("move_up");
  }

  const fallbackOrder: PhotoToolbarAction[] = ["move_down", "move_up", "set_cover", "remove"];
  for (const action of fallbackOrder) {
    if (available(action)) {
      return pick(action);
    }
  }
  return { kind: "upload" };
}

export function resolvePhotoFocusAfterRemoval(
  sortedBefore: ListingImageRecord[],
  removedIndex: number,
  minimumImages = 0,
): PendingPhotoFocus {
  const remaining = sortedBefore.filter((_, index) => index !== removedIndex);
  if (remaining.length === 0) {
    return { kind: "upload" };
  }
  const focusIndex = Math.min(removedIndex, remaining.length - 1);
  const target = remaining[focusIndex];
  if (!target) {
    return { kind: "upload" };
  }
  return resolveUsablePhotoButtonFocus(
    target.id,
    focusIndex,
    remaining.length,
    "move_up",
    minimumImages,
  );
}

export function applyPendingPhotoFocus(pending: PendingPhotoFocus | null): void {
  if (!pending) {
    return;
  }
  if (pending.kind === "upload") {
    focusListingPhotoUpload();
    return;
  }
  const button = document.querySelector<HTMLButtonElement>(
    photoActionSelector(pending.imageId, pending.action),
  );
  if (button && !button.disabled) {
    button.focus();
    return;
  }
  focusListingPhotoUpload();
}

export function ImageManager({
  listingId,
  images,
  getToken,
  onImagesChange,
  minimumImages = 0,
}: ImageManagerProps) {
  const t = useTranslations("vendor");
  const tCommonRaw = useTranslations("common");
  const tCommon = useCallback((key: string) => tCommonRaw(key as never), [tCommonRaw]);
  const [localImages, setLocalImages] = useState<ListingImageRecord[]>(() =>
    sortByPosition(images),
  );
  const [pendingFiles, setPendingFiles] = useState<File[]>([]);
  const [pendingUploads, setPendingUploads] = useState<PendingUpload[]>([]);
  const [busy, setBusy] = useState(false);
  const [rejectNotice, setRejectNotice] = useState<string | null>(null);
  const pendingPhotoFocus = useRef<PendingPhotoFocus | null>(null);

  const apiClient = useMemo(
    () =>
      createApiClient({
        baseUrl: getApiBaseUrl(),
        getToken,
      }),
    [getToken],
  );

  const aiMediaClient = useMemo(() => createAiMediaClient(getToken), [getToken]);

  useEffect(() => {
    setLocalImages(sortByPosition(images));
  }, [images]);

  useEffect(() => {
    const pending = pendingPhotoFocus.current;
    if (!pending) {
      return;
    }
    pendingPhotoFocus.current = null;
    queueMicrotask(() => applyPendingPhotoFocus(pending));
  }, [localImages]);

  const totalCount = localImages.length + pendingFiles.length;
  const fileProgress = pendingUploads.map((upload) => upload.progress);

  const syncImages = useCallback(
    (next: ListingImageRecord[]) => {
      const sorted = sortByPosition(next);
      setLocalImages(sorted);
      onImagesChange?.(sorted);
    },
    [onImagesChange],
  );

  const handleReject = useCallback(
    (attemptedCount: number) => {
      if (attemptedCount > MAX_LISTING_IMAGES) {
        setRejectNotice(t("listings.images.limit_reached"));
      }
    },
    [t],
  );

  const runUpload = useCallback(
    async (filesToUpload: File[]) => {
      if (filesToUpload.length === 0 || busy) {
        return;
      }
      if (wouldExceedImageCap(localImages.length, filesToUpload.length)) {
        setRejectNotice(t("listings.images.limit_reached"));
        return;
      }

      setBusy(true);
      setRejectNotice(null);
      const uploads: PendingUpload[] = filesToUpload.map((file, index) => ({
        key: `${file.name}-${file.lastModified}-${index}`,
        file,
        progress: 0,
        error: null,
      }));
      setPendingUploads(uploads);

      const attached: ListingImageRecord[] = [];
      try {
        for (let index = 0; index < filesToUpload.length; index += 1) {
          const sourceFile = filesToUpload[index];
          if (!sourceFile) {
            continue;
          }

          const updateProgress = (progress: number) => {
            setPendingUploads((current) =>
              current.map((item, itemIndex) =>
                itemIndex === index ? { ...item, progress } : item,
              ),
            );
          };

          try {
            let prepared: File;
            try {
              prepared = await normalizeListingImage(sourceFile);
            } catch (caught) {
              const message = listingClientErrorMessage(
                caught instanceof NormalizeError ? caught.problem : "encode_failed",
                t,
              );
              setPendingUploads((current) =>
                current.map((item, itemIndex) =>
                  itemIndex === index ? { ...item, error: message, progress: 0 } : item,
                ),
              );
              continue;
            }
            const clientProblem = await validateListingImageFile(prepared);
            if (clientProblem) {
              const message = listingClientErrorMessage(clientProblem, t);
              setPendingUploads((current) =>
                current.map((item, itemIndex) =>
                  itemIndex === index ? { ...item, error: message, progress: 0 } : item,
                ),
              );
              continue;
            }
            const downscaled = await downscaleImageFile(prepared);
            // Dedup (flag `shared_canonical_photos`): skip bytes we already hold.
            const contentSha256 = await sha256Hex(downscaled);
            let publicId: string | null = null;
            if (contentSha256) {
              const dedup = await apiClient
                .request<DedupCheckResponse>(
                  `/vendor/listings/${listingId}/images/dedup?sha256=${contentSha256}`,
                )
                .catch(() => null);
              if (dedup?.enabled && (dedup.match === "listing" || dedup.match === "canonical")) {
                setRejectNotice(
                  t(
                    dedup.match === "canonical"
                      ? "listings.images.dedupCanonical"
                      : "listings.images.duplicate",
                  ),
                );
                updateProgress(100);
                continue;
              }
              if (dedup?.enabled && dedup.match === "own" && dedup.cloudinary_public_id) {
                publicId = dedup.cloudinary_public_id;
                updateProgress(100);
              }
            }
            if (publicId === null) {
              const signed = await apiClient.request<SignUploadResponse>("/media/sign", {
                method: "POST",
                body: JSON.stringify({
                  resource_kind: "listing",
                  file_size_bytes: downscaled.size,
                }),
              });
              const uploaded = await uploadWithRetry(downscaled, signed, updateProgress);
              publicId = uploaded.public_id;
            }
            const metadata = await apiClient.request<ListingImageRecord>(
              `/vendor/listings/${listingId}/images`,
              {
                method: "POST",
                body: JSON.stringify({
                  cloudinary_public_id: publicId,
                  ...(contentSha256 ? { content_sha256: contentSha256 } : {}),
                }),
              },
            );
            attached.push(metadata);
          } catch (caught) {
            const limitNotice = imageErrorNotice(caught, t);
            if (limitNotice) {
              setRejectNotice(limitNotice);
              setPendingUploads([]);
              setPendingFiles([]);
              if (attached.length > 0) syncImages([...localImages, ...attached]);
              return;
            }
            const message = uploadErrorDetail(caught, sourceFile.name, t, tCommon);
            setPendingUploads((current) =>
              current.map((item, itemIndex) =>
                itemIndex === index ? { ...item, error: message, progress: 0 } : item,
              ),
            );
            continue;
          }
        }

        syncImages([...localImages, ...attached]);
        setPendingFiles([]);
        // Keep failed rows on screen so the vendor sees why; drop the successes.
        setPendingUploads((current) => current.filter((item) => item.error !== null));
      } finally {
        setBusy(false);
      }
    },
    [apiClient, busy, listingId, localImages, syncImages, t, tCommon],
  );

  const handleFilesChange = useCallback(
    (files: File[]) => {
      setRejectNotice(null);
      if (wouldExceedImageCap(localImages.length, files.length)) {
        setRejectNotice(t("listings.images.limit_reached"));
        return;
      }
      setPendingFiles(files);
      void runUpload(files);
    },
    [localImages.length, runUpload, t],
  );

  const uploadsInFlight =
    busy ||
    pendingFiles.length > 0 ||
    pendingUploads.some((upload) => upload.error === null && upload.progress < 100);

  useEffect(() => {
    const handleBeforeUnload = (event: BeforeUnloadEvent) => {
      if (!uploadsInFlight) {
        return;
      }
      event.preventDefault();
      event.returnValue = "";
    };
    window.addEventListener("beforeunload", handleBeforeUnload);
    return () => window.removeEventListener("beforeunload", handleBeforeUnload);
  }, [uploadsInFlight]);

  const moveImage = useCallback(
    async (fromIndex: number, direction: -1 | 1) => {
      const sorted = sortByPosition(localImages);
      const targetIndex = fromIndex + direction;
      if (targetIndex < 0 || targetIndex >= sorted.length) {
        return;
      }
      const next = [...sorted];
      const current = next[fromIndex];
      const swap = next[targetIndex];
      if (!current || !swap) {
        return;
      }
      next[fromIndex] = swap;
      next[targetIndex] = current;
      if (illustrationWouldLead(next)) {
        setRejectNotice(t("listings.images.illustration.notAPhoto"));
        return;
      }
      const movedId = current.id;
      pendingPhotoFocus.current = resolveUsablePhotoButtonFocus(
        movedId,
        targetIndex,
        sorted.length,
        direction === -1 ? "move_up" : "move_down",
        minimumImages,
      );
      const reordered = await apiClient.request<ListingImageRecord[]>(
        `/vendor/listings/${listingId}/images/reorder`,
        {
          method: "PATCH",
          body: JSON.stringify({ image_ids: next.map((image) => image.id) }),
        },
      );
      syncImages(reordered);
    },
    [apiClient, listingId, localImages, minimumImages, syncImages, t],
  );

  const setCover = useCallback(
    async (imageId: string) => {
      const sorted = sortByPosition(localImages);
      const index = sorted.findIndex((image) => image.id === imageId);
      if (index <= 0) {
        return;
      }
      const next = [sorted[index], ...sorted.filter((_, itemIndex) => itemIndex !== index)];
      const filtered = next.filter((image): image is ListingImageRecord => Boolean(image));
      if (illustrationWouldLead(filtered)) {
        setRejectNotice(t("listings.images.illustration.notAPhoto"));
        return;
      }
      pendingPhotoFocus.current = resolveUsablePhotoButtonFocus(
        imageId,
        0,
        filtered.length,
        "set_cover",
        minimumImages,
      );
      const reordered = await apiClient.request<ListingImageRecord[]>(
        `/vendor/listings/${listingId}/images/reorder`,
        {
          method: "PATCH",
          body: JSON.stringify({
            image_ids: filtered.map((image) => image.id),
          }),
        },
      );
      syncImages(reordered);
    },
    [apiClient, listingId, localImages, minimumImages, syncImages, t],
  );

  const detachImage = useCallback(
    async (imageId: string) => {
      if (wouldDropBelowImageMinimum(localImages.length, 1, minimumImages)) {
        setRejectNotice(t("listings.images.minimum_required", { count: minimumImages }));
        return;
      }
      const rest = sortByPosition(localImages).filter((image) => image.id !== imageId);
      if (illustrationWouldLead(rest)) {
        setRejectNotice(t("listings.images.illustration.notAPhoto"));
        return;
      }
      const sorted = sortByPosition(localImages);
      const removedIndex = sorted.findIndex((image) => image.id === imageId);
      pendingPhotoFocus.current =
        removedIndex >= 0
          ? resolvePhotoFocusAfterRemoval(sorted, removedIndex, minimumImages)
          : { kind: "upload" };
      await apiClient.request<void>(`/vendor/listings/${listingId}/images/${imageId}`, {
        method: "DELETE",
      });
      syncImages(localImages.filter((image) => image.id !== imageId));
    },
    [apiClient, listingId, localImages, minimumImages, syncImages, t],
  );

  const retryFailedUpload = useCallback(() => {
    const failed = pendingUploads.filter((upload) => upload.error !== null);
    if (failed.length === 0) {
      return;
    }
    const files = failed.map((upload) => upload.file);
    setPendingFiles(files);
    setPendingUploads([]);
    void runUpload(files);
  }, [pendingUploads, runUpload]);

  return (
    <section
      id="photos"
      data-testid="listing-image-manager"
      style={{ display: "grid", gap: "var(--sp-4)" }}
    >
      <header style={{ display: "grid", gap: "var(--sp-2)" }}>
        <h2>{t("listings.images.heading")}</h2>
        <p>
          {t("listings.images.intro", {
            count: totalCount,
            max: MAX_LISTING_IMAGES,
          })}
        </p>
      </header>

      <ListingPhotoGuidance />

      {localImages.length > 0 ? (
        <ul
          data-testid="listing-image-list"
          style={{
            listStyle: "none",
            margin: 0,
            padding: 0,
            display: "grid",
            gap: "var(--sp-3)",
          }}
        >
          {sortByPosition(localImages).map((image, index) => {
            const photoLabel = listingPhotoPositionLabel(t, image.position);
            const actionLabel = (text: string) => `${text}, ${photoLabel}`;
            return (
              <li
                key={image.id}
                data-testid={`listing-image-${index}`}
                style={{
                  display: "grid",
                  gridTemplateColumns: "auto 1fr auto",
                  gap: "var(--sp-3)",
                  alignItems: "center",
                  border: "1px solid var(--border)",
                  borderRadius: "var(--r)",
                  padding: "var(--sp-3)",
                }}
              >
                <CloudinaryImage
                  publicId={image.cloudinary_public_id}
                  alt={t("listings.images.alt", { position: image.position })}
                  width={72}
                  ratio={1}
                />
                <div style={{ display: "grid", gap: "var(--sp-2)" }}>
                  <span>
                    {image.position === 1
                      ? t("listings.images.cover_badge")
                      : t("listings.images.position_label", {
                          position: image.position,
                        })}
                  </span>
                </div>
                <div
                  style={{
                    display: "flex",
                    flexDirection: "column",
                    gap: "var(--sp-1)",
                  }}
                >
                  <button
                    type="button"
                    data-photo-action={`${image.id}:move_up`}
                    aria-label={actionLabel(t("listings.images.move_up"))}
                    disabled={index === 0 || busy}
                    onClick={() => moveImage(index, -1)}
                    style={{ minHeight: "44px", minWidth: "44px" }}
                  >
                    {t("listings.images.move_up")}
                  </button>
                  <button
                    type="button"
                    data-photo-action={`${image.id}:move_down`}
                    aria-label={actionLabel(t("listings.images.move_down"))}
                    disabled={index === localImages.length - 1 || busy}
                    onClick={() => moveImage(index, 1)}
                    style={{ minHeight: "44px", minWidth: "44px" }}
                  >
                    {t("listings.images.move_down")}
                  </button>
                  {image.position !== 1 ? (
                    <button
                      type="button"
                      data-photo-action={`${image.id}:set_cover`}
                      aria-label={actionLabel(t("listings.images.set_cover"))}
                      onClick={() => setCover(image.id)}
                      disabled={busy}
                      style={{ minHeight: "44px", minWidth: "44px" }}
                    >
                      {t("listings.images.set_cover")}
                    </button>
                  ) : null}
                  <button
                    type="button"
                    data-photo-action={`${image.id}:remove`}
                    aria-label={actionLabel(t("listings.images.remove"))}
                    disabled={
                      busy || wouldDropBelowImageMinimum(localImages.length, 1, minimumImages)
                    }
                    onClick={() => detachImage(image.id)}
                    style={{ minHeight: "44px", minWidth: "44px" }}
                  >
                    {t("listings.images.remove")}
                  </button>
                </div>
              </li>
            );
          })}
        </ul>
      ) : null}

      <IllustrationPanel
        client={aiMediaClient}
        listingId={listingId}
        canAdd={
          localImages.some((image) => image.position === 1) &&
          localImages.length < MAX_LISTING_IMAGES
        }
        onAccepted={(accepted) =>
          syncImages([
            ...localImages,
            {
              id: accepted.image_id,
              cloudinary_public_id: accepted.public_id,
              position: accepted.position,
            },
          ])
        }
      />

      {minimumImages > 0 && localImages.length <= minimumImages ? (
        <p role="note">{t("listings.images.minimum_required", { count: minimumImages })}</p>
      ) : null}

      {totalCount < MAX_LISTING_IMAGES ? (
        <UploadDropzone
          files={pendingFiles}
          onFilesChange={handleFilesChange}
          onReject={handleReject}
          fileProgress={fileProgress}
          dropLabel={t("listings.images.drop_label")}
          browseLabel={t("listings.images.browse_label")}
          moveUpLabel={t("listings.images.move_up")}
          moveDownLabel={t("listings.images.move_down")}
          removeLabel={t("listings.images.remove")}
          compressHint={t("listings.images.compress_hint")}
          progressPercentLabel={(percent) => t("listings.images.upload_progress", { percent })}
        />
      ) : null}

      {rejectNotice ? (
        <p role="alert" data-testid="image-limit-notice">
          {rejectNotice}
        </p>
      ) : null}

      {pendingUploads.some((upload) => upload.error) ? (
        <ul
          className="m-0 list-none p-0"
          style={{ display: "grid", gap: "var(--sp-2)" }}
          data-testid="listing-image-upload-errors"
        >
          {pendingUploads
            .filter((upload) => upload.error)
            .map((upload) => (
              <li key={upload.key} role="alert" className="text-sm text-danger">
                {upload.file.name}: {upload.error}
              </li>
            ))}
        </ul>
      ) : null}

      {pendingUploads.some((upload) => upload.error) ? (
        <button
          type="button"
          data-testid="retry-upload-button"
          onClick={retryFailedUpload}
          style={{ minHeight: "44px" }}
        >
          {t("listings.images.retry")}
        </button>
      ) : null}
    </section>
  );
}
