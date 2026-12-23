import { cldCoverUrl } from "@vergeo/ui/src/media/cloudinary-url";

import { ExternalUrlImage } from "../../../../../lib/media/external-url-image";

export function isCloudinaryPublicId(value: string): boolean {
  return !value.startsWith("http://") && !value.startsWith("https://");
}

export function isCloudinaryUploadUrl(value: string): boolean {
  return /^https:\/\/res\.cloudinary\.com\/[^/]+\/image\/upload\/.+/.test(value);
}

const ALLOWED_IMAGE_HOSTS = new Set(["res.cloudinary.com"]);

export function isAllowedVendorMediaUrl(value: string): boolean {
  if (!value.startsWith("https://")) {
    return false;
  }
  try {
    return ALLOWED_IMAGE_HOSTS.has(new URL(value).hostname);
  } catch {
    return false;
  }
}

export function VendorCoverImage({
  coverUrl,
  alt,
  priority = false,
  sizes = "(max-width: 360px) 100vw, 720px",
}: {
  coverUrl: string;
  alt: string;
  priority?: boolean;
  sizes?: string;
}) {
  if (isCloudinaryPublicId(coverUrl) || isCloudinaryUploadUrl(coverUrl)) {
    // Smart-crop (c_fill,g_auto) to the 21:9 banner; vendors keep text in the centre 60%.
    const src = cldCoverUrl(coverUrl, { width: 720 });
    if (!src) {
      return <div aria-hidden className="h-full w-full bg-bg-2" />;
    }
    const srcSet = [360, 720, 1080]
      .map((width) => `${cldCoverUrl(coverUrl, { width })} ${width}w`)
      .join(", ");
    return (
      <ExternalUrlImage
        src={src}
        srcSet={srcSet}
        sizes={sizes}
        alt={alt}
        width={720}
        height={309}
        priority={priority}
        className="h-full w-full object-cover"
      />
    );
  }

  if (!isAllowedVendorMediaUrl(coverUrl)) {
    return null;
  }

  return (
    <ExternalUrlImage
      src={coverUrl}
      alt={alt}
      width={720}
      height={309}
      priority={priority}
      className="h-full w-full object-cover"
    />
  );
}
