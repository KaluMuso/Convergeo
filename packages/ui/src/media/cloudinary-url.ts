import { ciPerfMediaUrl } from "./ci-perf-fixture";

const CLOUDINARY_HOST = "res.cloudinary.com";
// Keep 360w for the 100px gallery strip at 3x.
export const THUMBNAIL_WIDTHS = [96, 160, 240, 360] as const;
const DEFAULT_WIDTHS = [360, 720, 1080] as const;

export type CldUrlOptions = {
  width: number;
  quality?: number | "auto";
  cloudName?: string;
};

export type CldSrcSetOptions = {
  widths?: readonly number[];
  quality?: number | "auto";
  cloudName?: string;
};

function resolveCloudName(cloudName?: string): string | null {
  const resolved = cloudName ?? process.env.NEXT_PUBLIC_CLOUDINARY_CLOUD_NAME;
  if (!resolved || !resolved.trim()) {
    return null;
  }
  return resolved.trim();
}

/** Strip protocol-smuggling attempts while preserving intentional path slashes. */
export function sanitizePublicId(publicId: string): string {
  const trimmed = publicId.trim();
  if (!trimmed) {
    throw new Error("publicId must not be empty");
  }

  let sanitized = trimmed.replace(/^https?:\/\//i, "");
  sanitized = sanitized.replace(/:\/\//g, "");

  return sanitized;
}

export function cldUrl(publicId: string, options: CldUrlOptions): string {
  const fixtureUrl = ciPerfMediaUrl(publicId, options.width);
  if (fixtureUrl) return fixtureUrl;
  const safeId = sanitizePublicId(publicId);
  const cloud = resolveCloudName(options.cloudName);
  if (!cloud) {
    // Soft-fail: discovery grids must not throw when env is missing (ops gap).
    return "";
  }
  const quality = options.quality ?? "auto";
  const qualityToken = quality === "auto" ? "q_auto" : `q_${quality}`;

  return `https://${CLOUDINARY_HOST}/${cloud}/image/upload/f_auto,${qualityToken},w_${options.width}/${safeId}`;
}

export function cldLqipUrl(publicId: string, options?: { cloudName?: string }): string {
  const fixtureUrl = ciPerfMediaUrl(publicId, 24);
  if (fixtureUrl) return fixtureUrl;
  const safeId = sanitizePublicId(publicId);
  const cloud = resolveCloudName(options?.cloudName);
  if (!cloud) {
    return "";
  }
  return `https://${CLOUDINARY_HOST}/${cloud}/image/upload/w_24,e_blur:1000,q_30/${safeId}`;
}

export function cldSrcSet(publicId: string, options?: CldSrcSetOptions): string {
  const widths = options?.widths ?? DEFAULT_WIDTHS;
  return widths
    .map(
      (width) =>
        `${cldUrl(publicId, { width, quality: options?.quality, cloudName: options?.cloudName })} ${width}w`,
    )
    .join(", ");
}

const CLOUDINARY_UPLOAD_URL = /^(https:\/\/res\.cloudinary\.com\/[^/]+\/image\/upload\/)(.+)$/;

/**
 * Logo delivery: never crop. `pad` returns a `c_pad,b_auto` rendition at the
 * frame's aspect `ar` (default 1:1), so the whole mark sits inside with
 * auto-picked padding. Without `pad` it is `c_limit` (original aspect, whole mark
 * inside `width`), used to probe a logo's aspect cheaply.
 */
export function cldLogoUrl(
  value: string,
  options: { width: number; pad?: boolean; ar?: string; cloudName?: string },
): string {
  const transform = options.pad
    ? `f_auto,q_auto,c_pad,b_auto,ar_${options.ar ?? "1:1"},w_${options.width}`
    : `f_auto,q_auto,c_limit,w_${options.width}`;
  if (value.startsWith("https://")) {
    const match = CLOUDINARY_UPLOAD_URL.exec(value);
    if (!match) {
      // Only Cloudinary-hosted logos are delivered; other hosts fall back to initials.
      return "";
    }
    return `${match[1]}${transform}/${match[2]}`;
  }
  if (value.startsWith("http://")) {
    return "";
  }
  const cloud = resolveCloudName(options.cloudName);
  if (!cloud) {
    return "";
  }
  return `https://${CLOUDINARY_HOST}/${cloud}/image/upload/${transform}/${sanitizePublicId(value)}`;
}

/**
 * Cover delivery: smart-crop to the banner ratio around the subject
 * (`c_fill,g_auto`). Vendors keep text inside the centre 60% (safe zone).
 */
export function cldCoverUrl(value: string, options: { width: number; cloudName?: string }): string {
  const height = Math.round((options.width * 9) / 21);
  const transform = `f_auto,q_auto,c_fill,g_auto,w_${options.width},h_${height}`;
  if (value.startsWith("https://")) {
    // The vendor app stores the full upload link; only Cloudinary-hosted covers are resized.
    const match = CLOUDINARY_UPLOAD_URL.exec(value);
    return match ? `${match[1]}${transform}/${match[2]}` : "";
  }
  if (value.startsWith("http://")) {
    return "";
  }
  const cloud = resolveCloudName(options.cloudName);
  if (!cloud) {
    return "";
  }
  return `https://${CLOUDINARY_HOST}/${cloud}/image/upload/${transform}/${sanitizePublicId(value)}`;
}
