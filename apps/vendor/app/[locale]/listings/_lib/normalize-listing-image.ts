/**
 * Turn whatever the vendor picked (HEIC, JFIF, GIF, huge phone photos) into a
 * JPEG/PNG/WebP/AVIF under the 10 MiB signing limit — before validation, so
 * the vendor never hits a silent refusal.
 */
import { MAX_LISTING_IMAGE_BYTES } from "./listing-image-validate";

const MAX_EDGE_STEPS = [2400, 1600, 1200] as const;
const QUALITY_STEPS = [0.85, 0.7, 0.55] as const;
const NATIVE_OK = new Set(["image/jpeg", "image/png", "image/webp", "image/avif"]);

export type NormalizeProblem = "encode_failed";

export class NormalizeError extends Error {
  constructor(public readonly problem: NormalizeProblem) {
    super(problem);
  }
}

function extensionOf(name: string): string {
  const match = /\.([A-Za-z0-9]+)$/.exec(name);
  return match?.[1]?.toLowerCase() ?? "";
}

export function isHeicLike(file: Pick<File, "type" | "name">): boolean {
  const type = file.type.toLowerCase();
  const ext = extensionOf(file.name);
  return type === "image/heic" || type === "image/heif" || ext === "heic" || ext === "heif";
}

/** Types the browser reports oddly (JFIF/pjpeg) or that we re-encode (GIF). */
export function needsReencode(file: Pick<File, "type" | "name" | "size">): boolean {
  if (isHeicLike(file)) return true;
  if (!NATIVE_OK.has(file.type.toLowerCase())) return true; // jfif, pjpeg, gif, "" ...
  return file.size > MAX_LISTING_IMAGE_BYTES;
}

function looksLikeImage(file: Pick<File, "type" | "name">): boolean {
  if (file.type.startsWith("image/")) return true;
  return ["jfif", "jpe", "pjpeg", "pjp", "heic", "heif", "gif"].includes(extensionOf(file.name));
}

async function heicToJpeg(file: File): Promise<Blob> {
  const { default: heic2any } = await import("heic2any");
  const out = await heic2any({
    blob: file,
    toType: "image/jpeg",
    quality: 0.85,
  });
  const blob = Array.isArray(out) ? out[0] : out;
  if (!blob) throw new NormalizeError("encode_failed");
  return blob;
}

async function encodeJpeg(source: Blob, maxEdge: number, quality: number): Promise<Blob | null> {
  const bitmap = await createImageBitmap(source);
  try {
    const scale = Math.min(1, maxEdge / Math.max(bitmap.width, bitmap.height));
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(bitmap.width * scale));
    canvas.height = Math.max(1, Math.round(bitmap.height * scale));
    const context = canvas.getContext("2d");
    if (!context) return null;
    context.fillStyle = "#fff"; // GIF/PNG transparency -> white, not black
    context.fillRect(0, 0, canvas.width, canvas.height);
    context.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    return await new Promise<Blob | null>((resolve) =>
      canvas.toBlob(resolve, "image/jpeg", quality),
    );
  } finally {
    bitmap.close();
  }
}

/**
 * Returns a file the API will accept, or the original when it already is one.
 * Throws NormalizeError("encode_failed") if it cannot be read or squeezed under 10 MB.
 * Non-images are returned untouched so validation reports `invalid_type`.
 */
export async function normalizeListingImage(file: File): Promise<File> {
  if (!looksLikeImage(file) || !needsReencode(file)) return file;
  const baseName = file.name.replace(/\.[^.]+$/, "") || "listing-image";
  try {
    let source: Blob = file;
    if (isHeicLike(file)) {
      try {
        source = await createImageBitmap(file).then((b) => (b.close(), file));
      } catch {
        source = await heicToJpeg(file);
      }
    }
    for (const maxEdge of MAX_EDGE_STEPS) {
      for (const quality of QUALITY_STEPS) {
        const blob = await encodeJpeg(source, maxEdge, quality);
        if (blob && blob.size > 0 && blob.size <= MAX_LISTING_IMAGE_BYTES) {
          return new File([blob], `${baseName}.jpg`, {
            type: "image/jpeg",
            lastModified: Date.now(),
          });
        }
      }
    }
  } catch {
    // fall through
  }
  throw new NormalizeError("encode_failed");
}
