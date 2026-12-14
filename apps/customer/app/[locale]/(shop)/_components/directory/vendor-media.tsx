import { CloudinaryImageStatic } from "@vergeo/ui/src/media/cloudinary-image-static";

import { ExternalUrlImage } from "../../../../../lib/media/external-url-image";

export function isCloudinaryPublicId(value: string): boolean {
  return !value.startsWith("http://") && !value.startsWith("https://");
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

  return <ExternalUrlImage src={coverUrl} alt={alt} className="h-full w-full object-cover" />;
}

export function VendorLogoImage({
  logoUrl,
  alt,
  contain = false,
}: {
  logoUrl: string;
  alt: string;
  contain?: boolean;
}) {
  const fit = contain ? "object-contain" : "object-cover";

  if (isCloudinaryPublicId(logoUrl)) {
    return (
      <CloudinaryImageStatic
        publicId={logoUrl}
        alt={alt}
        width={160}
        ratio="1/1"
        sizes="80px"
        className={`h-full w-full ${fit}`}
      />
    );
  }

  return <ExternalUrlImage src={logoUrl} alt={alt} className={`h-full w-full ${fit}`} />;
}

export function vendorInitials(name: string): string {
  const trimmed = name.trim();
  if (!trimmed) {
    return "?";
  }
  return trimmed.charAt(0).toUpperCase();
}
