import { createServerClient } from "@vergeo/auth/server-client";
import { LOCALES, loadNamespace, type Locale } from "@vergeo/i18n";
import { EmptyState } from "@vergeo/ui/src/empty-state";
import { LinkButton } from "@vergeo/ui/src/link-button";
import { cookies } from "next/headers";
import Link from "next/link";
import { notFound } from "next/navigation";
import { createTranslator, type AbstractIntlMessages } from "next-intl";
import { getMessages, setRequestLocale } from "next-intl/server";

import { readCashOffer } from "../../../../../lib/cash-choosable";
import { fetchStorefrontConfig } from "../../../../../lib/storefront-config";
import { SoldByVendorLabel } from "../../_components/seller-name-link";
import { StandaloneListingBody } from "../../_components/standalone-listing/standalone-listing-body";
import { TierTable } from "../_components/tier-table";
import { fetchSupply, type SupplyDetail } from "../_lib/supplies-api";
import { getSuppliesTranslator } from "../_lib/translator";

import type { BuyBoxLabels, BuyBoxListing } from "../../_components/pdp/buy-box";
import type { PickupLocationPickerLabels } from "../../_components/pdp/pickup-location-picker";
import type { Metadata } from "next";

// Identity-dependent (can_buy) and flag-gated: render per request.
export const dynamic = "force-dynamic";

type PageProps = { params: Promise<{ locale: string; id: string }> };

type CatalogTranslator = (key: string, values?: Record<string, string | number>) => string;

async function getCatalogTranslator(locale: string): Promise<CatalogTranslator> {
  const baseMessages = await getMessages();
  const catalog = await loadNamespace(locale as Locale, "catalog");
  return createTranslator({
    locale,
    messages: { ...baseMessages, catalog } as AbstractIntlMessages,
    namespace: "catalog",
  }) as unknown as CatalogTranslator;
}

async function getOptionalAccessToken(): Promise<string | null> {
  const supabase = createServerClient(await cookies());
  const {
    data: { session },
  } = await supabase.auth.getSession();
  return session?.access_token ?? null;
}

function toBuyBoxListing(s: SupplyDetail, lowStockThreshold: number | null): BuyBoxListing {
  return {
    id: s.id,
    title: s.title,
    priceNgwee: s.base_price_ngwee,
    priceTiers: s.tiers.map((tier) => ({ minQty: tier.min_qty, priceNgwee: tier.price_ngwee })),
    condition: s.condition,
    productClass: s.product_class,
    stockMode: s.stock_mode,
    stockQty: s.stock_qty,
    lowStockThreshold,
    moq: s.moq,
    inStock: s.in_stock,
    saleUnit: s.sale_unit,
    unitStepMilli: s.unit_step_milli,
    minSteps: s.min_steps,
    leadTimeDays: s.lead_time_days,
    vendorCapacityPerWeek: s.vendor_capacity_per_week,
  };
}

function buyBoxLabels(t: CatalogTranslator): BuyBoxLabels {
  return {
    priceLabel: t("pdp.buyBox.priceLabel"),
    quantityLabel: t("pdp.buyBox.quantityLabel"),
    buyBoxAriaLabel: t("pdp.buyBox.ariaLabel"),
    decreaseLabel: t("pdp.buyBox.decrease"),
    increaseLabel: t("pdp.buyBox.increase"),
    decreaseSymbol: t("pdp.buyBox.decreaseSymbol"),
    increaseSymbol: t("pdp.buyBox.increaseSymbol"),
    addToCartLabel: t("pdp.buyBox.addToCart"),
    addingToCartLabel: t("pdp.buyBox.addingToCart"),
    addToCartErrorLabel: t("pdp.buyBox.addToCartError"),
    inStockLabel: t("pdp.buyBox.inStock"),
    outOfStockLabel: t("pdp.buyBox.outOfStock"),
    alwaysAvailableLabel: t("pdp.buyBox.alwaysAvailable"),
    singleVendorLabel: t("pdp.buyBox.singleVendor"),
    conditionNewLabel: t("pdp.condition.new"),
    conditionRefurbishedLabel: t("pdp.condition.refurbished"),
    conditionUsedLabel: t("pdp.condition.used"),
    conditionAuthenticityLabel: t("pdp.condition.authenticity"),
  };
}

function pickupLabels(t: CatalogTranslator): PickupLocationPickerLabels {
  return {
    heading: t("pdp.buyBox.pickup.heading"),
    selectAria: t("pdp.buyBox.pickup.selectAria"),
    placeholder: t("pdp.buyBox.pickup.placeholder"),
    loading: t("pdp.buyBox.pickup.loading"),
    loadError: t("pdp.buyBox.pickup.loadError"),
    unavailable: t("pdp.buyBox.pickup.unavailable"),
  };
}

export async function generateMetadata({ params }: PageProps): Promise<Metadata> {
  const { locale } = await params;
  const t = await getSuppliesTranslator(locale);
  return { title: t("metaTitle"), robots: { index: false, follow: false } };
}

export default async function SupplyDetailPage({ params }: PageProps) {
  const { locale, id } = await params;
  if (!LOCALES.includes(locale as Locale)) {
    notFound();
  }
  setRequestLocale(locale);
  const [t, catalog, accessToken] = await Promise.all([
    getSuppliesTranslator(locale),
    getCatalogTranslator(locale),
    getOptionalAccessToken(),
  ]);
  const [result, storefrontConfig, cashOffer] = await Promise.all([
    fetchSupply(id, accessToken),
    fetchStorefrontConfig(),
    readCashOffer(),
  ]);

  if (result.kind === "not_found") {
    notFound();
  }
  if (result.kind === "unavailable") {
    return (
      <div className="mx-auto w-full max-w-3xl py-10">
        <EmptyState
          title={t("unavailableTitle")}
          body={t("unavailableBody")}
          data-testid="supply-unavailable"
          action={
            <LinkButton
              href={`/${locale}/supplies/${encodeURIComponent(id)}`}
              variant="primary"
              className="rounded-lg text-sm"
              LinkComponent={Link}
            >
              {t("retry")}
            </LinkButton>
          }
        />
      </div>
    );
  }

  const supply = result.data;
  const gateBody =
    supply.buyer_status === null
      ? t("gate.bodyNone")
      : supply.buyer_status === "pending"
        ? t("gate.bodyPending")
        : t("gate.bodyBlocked");

  return (
    <div className="mx-auto flex w-full max-w-6xl flex-col gap-5 py-2 motion-rise md:py-4">
      <nav aria-label={t("breadcrumbAria")} className="text-sm">
        <Link
          href={`/${locale}/supplies`}
          className="text-primary hover:underline focus-visible:outline-none focus-visible:shadow-focusRing"
        >
          {t("back")}
        </Link>
      </nav>

      <header className="space-y-2" data-testid="supply-header">
        <h1 className="font-display text-2xl font-semibold text-text lg:text-3xl">
          {supply.title}
        </h1>
        <p className="text-sm text-text-2">
          <SoldByVendorLabel
            template={t("soldBy", { vendor: "{vendor}" })}
            locale={locale}
            vendorSlug={supply.vendor_slug}
            vendorName={supply.vendor_name}
            data-testid="supply-seller-link"
          />
        </p>
        <p className="text-sm text-text-2">{t("minOrder", { count: supply.moq })}</p>
      </header>

      <TierTable
        basePriceNgwee={supply.base_price_ngwee}
        moq={supply.moq}
        tiers={supply.tiers}
        labels={{
          heading: t("tiers.heading"),
          quantity: t("tiers.quantity"),
          unitPrice: t("tiers.unitPrice"),
          fromQty: (count) => t("tiers.fromQty", { count }),
          note: t("tiers.note"),
        }}
      />

      {supply.can_buy ? (
        <StandaloneListingBody
          locale={locale}
          listing={toBuyBoxListing(supply, storefrontConfig.lowStockThreshold)}
          sellerName={supply.vendor_name}
          images={supply.image_public_ids.map((publicId: string) => ({
            publicId,
            alt: supply.title,
          }))}
          cloudName={process.env.NEXT_PUBLIC_CLOUDINARY_CLOUD_NAME}
          galleryLabels={{
            empty: catalog("pdp.gallery.empty"),
            previous: catalog("pdp.gallery.previous"),
            next: catalog("pdp.gallery.next"),
          }}
          buyBoxLabels={buyBoxLabels(catalog)}
          pickupLabels={pickupLabels(catalog)}
          showCashOnDelivery={cashOffer !== null}
          codCapNgwee={cashOffer?.capNgwee ?? null}
        />
      ) : (
        <section
          aria-labelledby="supply-gate-heading"
          data-testid="supply-gate"
          className="flex flex-col gap-3 rounded border border-border bg-surface p-5"
        >
          <h2 id="supply-gate-heading" className="font-display text-lg text-text">
            {t("gate.title")}
          </h2>
          <p className="text-sm text-text-2">{gateBody}</p>
          <LinkButton
            href={`/${locale}/account/business`}
            variant="primary"
            className="self-start rounded-lg text-sm"
            LinkComponent={Link}
          >
            {t("gate.cta")}
          </LinkButton>
        </section>
      )}
    </div>
  );
}
