/** Cloudinary public ids of AI illustrations contain this folder (set server-side). */
export function isIllustrationImage(publicId: string): boolean {
  return `/${publicId}`.includes("/illustration/");
}

/** Drop AI illustrations (Google product data and social cards must show real photos only). */
export function withoutIllustrations(publicIds: string[]): string[] {
  return publicIds.filter((id) => !isIllustrationImage(id));
}
