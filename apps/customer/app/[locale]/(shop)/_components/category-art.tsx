"use client";

import { CategoryIcon } from "@vergeo/ui/src/category-icon-map";
import { IconTile } from "@vergeo/ui/src/icon-tile";
import { LcClipboardList } from "@vergeo/ui/src/lucide-icons";
import { CloudinaryImageStatic } from "@vergeo/ui/src/media/cloudinary-image-static";
import { useState } from "react";

export function CategoryArt({ slug, imagePublicId }: { slug: string; imagePublicId?: string }) {
  const [failed, setFailed] = useState(false);
  return imagePublicId && !failed ? (
    <span
      className="absolute inset-0"
      data-testid="category-image"
      ref={(stage) => {
        if (!stage) return;
        // The image may already have failed before hydration attached the listener.
        const img = stage.querySelector("img");
        if (!img || (img.currentSrc && img.complete && !img.naturalWidth)) setFailed(true);
      }}
      onErrorCapture={() => setFailed(true)}
    >
      <CloudinaryImageStatic
        publicId={imagePublicId}
        alt=""
        width={192}
        ratio="1/1"
        sizes="(max-width: 768px) 76px, 96px"
        className="h-full w-full object-cover transition-transform duration-slow ease-std group-hover:scale-105 motion-reduce:transition-none"
      />
    </span>
  ) : (
    <span
      className="absolute inset-0 flex items-center justify-center"
      data-testid="category-fallback-icon"
    >
      {slug === "office-stationery" ? (
        <IconTile hue="slate" size={48}>
          <LcClipboardList className="size-5" duotone aria-hidden />
        </IconTile>
      ) : (
        <CategoryIcon categorySlug={slug} size={48} />
      )}
    </span>
  );
}
