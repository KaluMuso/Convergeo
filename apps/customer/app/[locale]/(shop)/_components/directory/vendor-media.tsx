import { CloudinaryImageStatic } from "@vergeo/ui/src/media/cloudinary-image-static";

import { ExternalUrlImage } from "../../../../../lib/media/external-url-image";

export function isCloudinaryPublicId(value: string): boolean {
  return !value.startsWith("http://") && !value.startsWith("https://");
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
  if (isCloudinaryPublicId(coverUrl)) {
    return (
      <CloudinaryImageStatic
        publicId={coverUrl}
        alt={alt}
        width={720}
        ratio="21/9"
        sizes={sizes}
        priority={priority}
        className="h-full w-full"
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

export function VendorLogoImage({
  logoUrl,
  alt,
  contain = false,
  priority = false,
  sizes = "80px",
}: {
  logoUrl: string;
  alt: string;
  contain?: boolean;
  priority?: boolean;
  sizes?: string;
}) {
  const fit = contain ? "object-contain" : "object-cover";

  if (isCloudinaryPublicId(logoUrl)) {
    return (
      <CloudinaryImageStatic
        publicId={logoUrl}
        alt={alt}
        width={160}
        ratio="1/1"
        sizes={sizes}
        priority={priority}
        className={`h-full w-full ${fit}`}
      />
    );
  }

  if (!isAllowedVendorMediaUrl(logoUrl)) {
    return null;
  }

  return (
    <ExternalUrlImage
      src={logoUrl}
      alt={alt}
      width={160}
      height={160}
      priority={priority}
      className={`h-full w-full ${fit}`}
    />
  );
}

export function vendorInitials(name: string): string {
  const trimmed = name.trim();
  if (!trimmed) {
    return "?";
  }
  return trimmed.charAt(0).toUpperCase();
}
