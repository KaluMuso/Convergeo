/** Client-side checks aligned with `POST /media/sign` (10 MiB max, listing kinds). */

export const MAX_LISTING_IMAGE_COUNT = 8;
export const MAX_LISTING_IMAGE_BYTES = 10_485_760;
export const MIN_LISTING_IMAGE_EDGE_PX = 480;

export const ACCEPTED_LISTING_IMAGE_TYPES = new Set([
  "image/jpeg",
  "image/png",
  "image/webp",
  "image/avif",
]);

/** Stable codes matching API / admin vocabulary — UI maps these to i18n only. */
export type ListingImageValidationProblem =
  "invalid_type" | "too_large" | "blurry_document" | "encode_failed";

export function validateListingImageFileMeta(
  file: Pick<File, "type" | "size">,
): ListingImageValidationProblem | null {
  if (!ACCEPTED_LISTING_IMAGE_TYPES.has(file.type) || file.size < 1) {
    return "invalid_type";
  }
  if (file.size > MAX_LISTING_IMAGE_BYTES) {
    return "too_large";
  }
  return null;
}

/** Reject tiny images that will look blurry on the shop — header-only, no extra deps. */
export async function validateListingImageDimensions(
  file: File,
): Promise<ListingImageValidationProblem | null> {
  if (!file.type.startsWith("image/")) {
    return null;
  }
  try {
    const bitmap = await createImageBitmap(file);
    const longest = Math.max(bitmap.width, bitmap.height);
    bitmap.close();
    if (longest < MIN_LISTING_IMAGE_EDGE_PX) {
      return "blurry_document";
    }
  } catch {
    return null;
  }
  return null;
}

export async function validateListingImageFile(
  file: File,
): Promise<ListingImageValidationProblem | null> {
  const meta = validateListingImageFileMeta(file);
  if (meta) {
    return meta;
  }
  return validateListingImageDimensions(file);
}
