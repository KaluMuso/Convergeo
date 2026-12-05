import { CloudinaryImageStatic } from "@vergeo/ui/src/media/cloudinary-image-static";
import { VendorShopCoverPlaceholder } from "@vergeo/ui/src/vendor-shop-cover-placeholder";

import { ExternalUrlImage } from "../../../../lib/media/external-url-image";

type HomeVendorCardCoverProps = {
  coverUrl: string | null;
  placeholderLabel: string;
};

function isCloudinaryPublicId(value: string): boolean {
  return !value.startsWith("http://") && !value.startsWith("https://");
}

const coverClassName = "absolute inset-0 h-full w-full object-cover";

/**
 * Top-vendors rail cover: vendor banner when set, otherwise the shared placeholder.
 */
export function HomeVendorCardCover({ coverUrl, placeholderLabel }: HomeVendorCardCoverProps) {
  if (!coverUrl) {
    return <VendorShopCoverPlaceholder label={placeholderLabel} className={coverClassName} />;
  }

  if (isCloudinaryPublicId(coverUrl)) {
    return (
      <CloudinaryImageStatic
        publicId={coverUrl}
        alt=""
        width={640}
        ratio="16/9"
        className={coverClassName}
      />
    );
  }

  return (
    <span aria-hidden className={`block ${coverClassName}`}>
      <ExternalUrlImage src={coverUrl} alt="" className={coverClassName} />
    </span>
  );
}
