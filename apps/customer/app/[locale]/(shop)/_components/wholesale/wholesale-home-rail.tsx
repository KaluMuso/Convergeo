"use client";

import { getBrowserClient } from "@vergeo/auth/browser-client-lazy";
import { createApiClient } from "@vergeo/config";
import { useEffect, useMemo, useState } from "react";

import { getApiBaseUrl } from "../../../../../lib/api-base-url";
import { usePilotHideConfig } from "../../../../../lib/pilot-hide-context";
import { lowestTierUnitNgwee } from "../../../../../lib/wholesale-tiers";
import { HomeProductRail } from "../home-default";
import type { CatalogListing } from "../plp/listing-grid";
import type { ListingCardLabels } from "../plp/listing-card";

import { BuyForBusinessCta } from "./buy-for-business-cta";

type WholesaleApiItem = {
  id: string;
  title: string;
  product_slug: string | null;
  vendor_name: string;
  vendor_slug?: string | null;
  price_ngwee: number;
  compare_at_ngwee?: number | null;
  condition: string;
  in_stock: boolean;
  image_public_id: string | null;
  rating: number;
  review_count: number;
  distance_m: number | null;
  moq?: number;
  price_tiers?: { min_qty: number; price_ngwee: number }[] | null;
};

type WholesaleHomeRailProps = {
  locale: string;
  title: string;
  gateTitle: string;
  gateBody: string;
  applyLabel: string;
  labels: ListingCardLabels;
};

function mapWholesaleListing(item: WholesaleApiItem): CatalogListing {
  const tierFloor = lowestTierUnitNgwee(item.price_tiers);
  return {
    id: item.id,
    title: item.title,
    productSlug: item.product_slug,
    vendorName: item.vendor_name,
    vendorSlug: item.vendor_slug ?? null,
    priceNgwee: tierFloor ?? item.price_ngwee,
    oldNgwee: item.compare_at_ngwee ?? undefined,
    condition: item.condition,
    inStock: item.in_stock,
    imagePublicId: item.image_public_id,
    rating: item.rating,
    reviewCount: item.review_count,
    distanceM: item.distance_m,
    belowMedian: false,
    deliveryAvailable: false,
    pickupAvailable: false,
    priceTiers: item.price_tiers ?? undefined,
    moq: item.moq,
    wholesale: true,
  };
}

export function WholesaleHomeRail({
  locale,
  title,
  gateTitle,
  gateBody,
  applyLabel,
  labels,
}: WholesaleHomeRailProps) {
  const { businessBuyers } = usePilotHideConfig();
  const [listings, setListings] = useState<CatalogListing[]>([]);
  const [gated, setGated] = useState(false);
  const [loaded, setLoaded] = useState(false);

  const client = useMemo(
    () =>
      createApiClient({
        baseUrl: getApiBaseUrl(),
        getToken: async () => {
          const supabase = await getBrowserClient();
          const { data } = await supabase.auth.getSession();
          return data.session?.access_token ?? null;
        },
      }),
    [],
  );

  useEffect(() => {
    if (!businessBuyers) {
      return;
    }
    let cancelled = false;
    void (async () => {
      try {
        const data = await client.request<{ items?: WholesaleApiItem[] }>(
          "/catalog/listings?wholesale=true&limit=8&sort=newest",
        );
        if (cancelled) {
          return;
        }
        setListings((data.items ?? []).map(mapWholesaleListing));
        setGated(false);
      } catch (error) {
        const status =
          typeof error === "object" &&
          error !== null &&
          "status" in error &&
          typeof (error as { status: unknown }).status === "number"
            ? (error as { status: number }).status
            : null;
        if (status === 403) {
          setGated(true);
        }
        setListings([]);
      } finally {
        if (!cancelled) {
          setLoaded(true);
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [businessBuyers, client]);

  if (!businessBuyers || !loaded) {
    return null;
  }

  if (gated) {
    return (
      <section aria-labelledby="home-rail-wholesale" className="home-rail flex flex-col gap-3">
        <h2 id="home-rail-wholesale" className="font-display text-h3 font-bold text-display-ink">
          {title}
        </h2>
        <BuyForBusinessCta
          locale={locale}
          heading={gateTitle}
          body={gateBody}
          applyLabel={applyLabel}
          className="rounded-lg border border-border bg-surface p-4"
        />
      </section>
    );
  }

  if (listings.length === 0) {
    return null;
  }

  return (
    <HomeProductRail
      id="home-rail-wholesale"
      title={title}
      viewAllHref={`/${locale}/account/business`}
      viewAllLabel={applyLabel}
      listings={listings}
      locale={locale}
      labels={labels}
      priorityCount={0}
    />
  );
}