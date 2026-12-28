"use client";

import { LcImage } from "@vergeo/ui/src/lucide-icons";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";

import { CloudinaryImage } from "../../../../../../packages/ui/src/media/cloudinary-image";
import { MAX_LISTING_IMAGE_COUNT, MIN_LISTING_IMAGE_EDGE_PX } from "../_lib/listing-image-validate";
import {
  LISTING_PHOTO_EXAMPLE_BAD_PUBLIC_ID,
  LISTING_PHOTO_EXAMPLE_GOOD_PUBLIC_ID,
} from "../_lib/listing-photo-examples";

const DISMISS_STORAGE_KEY = "vergeo5.vendor.listing-photo-guidance.dismissed";

const TIP_KEYS = ["background", "light", "angles", "limit", "cover", "clean", "minSize"] as const;

function ListingPhotoExampleFrame({
  publicId,
  alt,
  borderClass,
  badTreatment,
}: {
  publicId: string | undefined;
  alt: string;
  borderClass: string;
  badTreatment?: boolean;
}) {
  if (!publicId) {
    return (
      <div
        className={`flex aspect-square w-full items-center justify-center rounded-lg border bg-bg-2 ${borderClass}`}
        data-testid="listing-photo-example-placeholder"
        aria-hidden={alt === "" ? true : undefined}
      >
        <LcImage className="size-10 text-text-3" aria-hidden />
      </div>
    );
  }

  const image = <CloudinaryImage publicId={publicId} alt={alt} width={160} ratio={1} />;

  if (badTreatment) {
    return (
      <div
        className={`overflow-hidden rounded-lg border bg-surface ${borderClass}`}
        style={{ filter: "blur(2px) brightness(0.55) contrast(0.85)" }}
        aria-hidden
      >
        {image}
      </div>
    );
  }

  return (
    <div className={`overflow-hidden rounded-lg border bg-surface ${borderClass}`}>{image}</div>
  );
}

/**
 * Dismissible photo tips at the upload step. Native `<details>` for zero-JS
 * expand; one small client island for dismiss persistence only.
 */
export function ListingPhotoGuidance() {
  const t = useTranslations("vendor");
  const [dismissed, setDismissed] = useState(true);

  useEffect(() => {
    try {
      setDismissed(window.localStorage.getItem(DISMISS_STORAGE_KEY) === "1");
    } catch {
      setDismissed(false);
    }
  }, []);

  const dismiss = useCallback(() => {
    try {
      window.localStorage.setItem(DISMISS_STORAGE_KEY, "1");
    } catch {
      /* quota / private mode */
    }
    setDismissed(true);
  }, []);

  if (dismissed) {
    return null;
  }

  return (
    <aside
      className="rounded-xl border border-border bg-bg-2 p-3 text-sm text-text-2"
      data-testid="listing-photo-guidance"
      aria-labelledby="listing-photo-guidance-title"
    >
      <div className="mb-2 flex items-start justify-between gap-2">
        <p id="listing-photo-guidance-title" className="text-sm font-semibold text-text">
          {t("listings.images.guidance.heading")}
        </p>
        <button
          type="button"
          className="min-h-11 shrink-0 px-2 text-xs font-medium text-primary underline"
          onClick={dismiss}
          data-testid="listing-photo-guidance-dismiss"
        >
          {t("listings.images.guidance.dismiss")}
        </button>
      </div>

      <ul className="m-0 list-disc space-y-1 ps-4">
        {TIP_KEYS.map((key) => (
          <li key={key}>
            {t(`listings.images.guidance.tips.${key}`, {
              max: MAX_LISTING_IMAGE_COUNT,
              minEdge: MIN_LISTING_IMAGE_EDGE_PX,
            })}
          </li>
        ))}
      </ul>

      <div
        className="mt-3 grid grid-cols-2 gap-2"
        role="group"
        aria-label={t("listings.images.guidance.examplesLabel")}
      >
        <figure className="m-0 flex flex-col gap-1">
          <ListingPhotoExampleFrame
            publicId={LISTING_PHOTO_EXAMPLE_GOOD_PUBLIC_ID}
            alt={t("listings.images.guidance.goodAlt")}
            borderClass="border-success/40"
          />
          <figcaption className="text-xs font-medium text-success">
            {t("listings.images.guidance.goodLabel")}
          </figcaption>
        </figure>
        <figure className="m-0 flex flex-col gap-1">
          <ListingPhotoExampleFrame
            publicId={LISTING_PHOTO_EXAMPLE_BAD_PUBLIC_ID}
            alt=""
            borderClass="border-danger/40"
            badTreatment
          />
          <figcaption className="text-xs font-medium text-danger">
            {t("listings.images.guidance.badLabel")}
          </figcaption>
        </figure>
      </div>
    </aside>
  );
}
