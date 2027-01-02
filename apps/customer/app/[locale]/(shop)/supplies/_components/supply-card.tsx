import { formatK } from "@vergeo/i18n";
import { CloudinaryImageStatic } from "@vergeo/ui/src/media/cloudinary-image-static";
import Link from "next/link";

import type { SupplyItem } from "../_lib/supplies-api";

export type SupplyCardLabels = {
  from: (price: string) => string;
  minOrder: (count: number) => string;
  inStock: string;
  outOfStock: string;
  soldBy: (vendor: string) => string;
};

type SupplyCardProps = {
  locale: string;
  item: SupplyItem;
  cloudName?: string;
  labels: SupplyCardLabels;
};

export function SupplyCard({ locale, item, cloudName, labels }: SupplyCardProps) {
  const imageId = item.image_public_ids[0];
  return (
    <li className="min-w-0" data-testid="supply-card">
      <Link
        href={`/${locale}/supplies/${item.id}`}
        className="flex h-full flex-col overflow-hidden rounded border border-border bg-surface focus-visible:outline-none focus-visible:shadow-focusRing"
      >
        <div className="aspect-square w-full bg-bg-2">
          {imageId ? (
            <CloudinaryImageStatic
              publicId={imageId}
              alt={item.title}
              width={480}
              ratio={1}
              cloudName={cloudName}
              sizes="(max-width: 640px) 50vw, (max-width: 1100px) 33vw, 25vw"
              className="h-full w-full rounded-none product-photo"
            />
          ) : null}
        </div>
        <div className="flex flex-1 flex-col gap-1 p-3">
          <h2 className="line-clamp-2 text-sm font-medium text-text">{item.title}</h2>
          <p className="text-xs text-text-2">{labels.soldBy(item.vendor_name)}</p>
          <p className="mt-1 text-base font-semibold tabular-nums text-text">
            {labels.from(formatK(item.best_price_ngwee))}
          </p>
          <p className="text-xs text-text-2">{labels.minOrder(item.moq)}</p>
          <p className={`text-xs ${item.in_stock ? "text-success" : "text-text-3"}`}>
            {item.in_stock ? labels.inStock : labels.outOfStock}
          </p>
        </div>
      </Link>
    </li>
  );
}
