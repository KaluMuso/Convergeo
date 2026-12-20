/** Cloudinary public ids of AI illustrations contain this folder (set server-side). */
export function isIllustrationImage(publicId: string): boolean {
  return `/${publicId}`.includes("/illustration/");
}
