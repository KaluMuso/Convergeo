"use client";

import { useTranslations } from "next-intl";
import { useCallback } from "react";

import { BuyBox, type BuyBoxLabels, type BuyBoxListing } from "../pdp/buy-box";
import { PdpGallery, type PdpGalleryImage } from "../pdp/gallery";

import type { PickupLocationPickerLabels } from "../pdp/pickup-location-picker";

export type StandaloneListingBodyProps = {
  locale: string;
  listing: BuyBoxListing;
  images: PdpGalleryImage[];
  sellerName: string;
  cloudName?: string;
  galleryLabels: {
    empty: string;
    previous: string;
    next: string;
  };
  buyBoxLabels: BuyBoxLabels;
  pickupLabels: PickupLocationPickerLabels;
  /** Cash-on-delivery line. Off unless cash can be chosen (see lib/cash-choosable.ts). */
  showCashOnDelivery?: boolean;
  /** Real cash limit (ngwee); null hides the cash line. */
  codCapNgwee?: number | null;
};

export function StandaloneListingBody({
  locale,
  listing,
  images,
  sellerName,
  cloudName,
  galleryLabels,
  buyBoxLabels,
  pickupLabels,
  showCashOnDelivery = false,
  codCapNgwee = null,
}: StandaloneListingBodyProps) {
  const t = useTranslations("catalog");
  const indicatorLabel = useCallback(
    (current: number, total: number) => t("pdp.gallery.indicator", { current, total }),
    [t],
  );

  return (
    <div
      data-pdp-zoom-root
      className="grid gap-5 lg:grid-cols-[minmax(0,1.1fr)_minmax(20rem,0.9fr)] lg:items-start"
    >
      <PdpGallery
        images={images}
        cloudName={cloudName}
        emptyLabel={galleryLabels.empty}
        previousLabel={galleryLabels.previous}
        nextLabel={galleryLabels.next}
        indicatorLabel={indicatorLabel}
      />
      <div data-pdp-zoom-target className="min-w-0">
        <BuyBox
          listing={listing}
          labels={buyBoxLabels}
          pickupLabels={pickupLabels}
          singleVendor={false}
          seller={{
            displayName: sellerName,
            preferred: false,
            ratingLabel: null,
          }}
          locale={locale}
          showCashOnDelivery={showCashOnDelivery}
          codCapNgwee={codCapNgwee}
        />
      </div>
    </div>
  );
}
