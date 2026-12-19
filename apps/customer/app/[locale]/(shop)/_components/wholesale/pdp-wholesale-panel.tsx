"use client";

import { getBrowserClient } from "@vergeo/auth/browser-client-lazy";
import { createApiClient } from "@vergeo/config";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";

import { getApiBaseUrl } from "../../../../../lib/api-base-url";
import { usePilotHideConfig } from "../../../../../lib/pilot-hide-context";
import type { ApiPriceTier } from "../../../../../lib/wholesale-tiers";

import { BuyForBusinessCta } from "./buy-for-business-cta";
import { TierMoqTable } from "./tier-moq-table";

type PdpWholesalePanelProps = {
  locale: string;
  productSlug: string;
  listingId: string;
  retailMoq: number;
};

type ProductWire = {
  listings?: Array<{ id: string; moq: number; price_tiers?: ApiPriceTier[] | null }>;
};

export function PdpWholesalePanel({
  locale,
  productSlug,
  listingId,
  retailMoq,
}: PdpWholesalePanelProps) {
  const t = useTranslations("catalog");
  const { businessBuyers } = usePilotHideConfig();
  const [tiers, setTiers] = useState<ApiPriceTier[] | null>(null);
  const [moq, setMoq] = useState(retailMoq);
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
        const product = await client.request<ProductWire>(
          `/products/${encodeURIComponent(productSlug)}`,
        );
        if (cancelled) {
          return;
        }
        const listing = product.listings?.find((row) => row.id === listingId);
        if (listing?.price_tiers?.length) {
          setTiers(listing.price_tiers);
          setMoq(listing.moq ?? retailMoq);
        } else {
          setTiers(null);
        }
      } catch {
        if (!cancelled) {
          setTiers(null);
        }
      } finally {
        if (!cancelled) {
          setLoaded(true);
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [businessBuyers, client, listingId, productSlug, retailMoq]);

  if (!businessBuyers || !loaded) {
    return null;
  }

  if (tiers?.length) {
    return (
      <TierMoqTable
        tiers={tiers}
        moq={moq}
        ladderHeading={t("wholesale.tierHeading")}
        rangeLabel={String(t.raw("wholesale.tierRange"))}
        openRangeLabel={String(t.raw("wholesale.tierOpenRange"))}
        unitLabel={t("wholesale.unitEach")}
        moqLabel={t("wholesale.moq", { count: moq })}
        className="rounded-lg border border-border bg-surface p-3"
      />
    );
  }

  return (
    <BuyForBusinessCta
      locale={locale}
      heading={t("wholesale.buyForBusinessHeading")}
      body={t("wholesale.buyForBusinessBody")}
      applyLabel={t("wholesale.buyForBusinessCta")}
      className="rounded-lg border border-dashed border-border bg-surface p-3"
    />
  );
}