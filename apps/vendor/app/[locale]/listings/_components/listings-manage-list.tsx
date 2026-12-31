"use client";

import { useSession } from "@vergeo/auth/use-session";
import { CloudinaryImage } from "@vergeo/ui/src/media/cloudinary-image";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useState } from "react";

import { VendorEmptyState, VendorErrorState } from "../../_components/async-state";
import { useBusinessType } from "../../_components/business-type-context";
import { VendorGrid } from "../../_components/vendor-page";
import { VendorRouteHeader } from "../../_components/vendor-route-header";
import { ListSkeleton } from "../../_components/vendor-skeletons";
import { vendorErrorMessageKey } from "../../_lib/vendor-errors";
import { createManageClient, type ListingSummary } from "../[id]/edit/_lib/manage-client";
import { Badge, PriceBlock } from "../new/_lib/ui";

import { ListingStatusGuide, ListingTipsPanel, ListingVisibilityHint } from "./listing-guide";
import { ListingProductStatusChip } from "./listing-product-status";
import { PlanUsageCard } from "./plan-usage-card";

type ListingsManageListProps = {
  locale: string;
};

function statusLabel(status: string, labels: Record<string, string>): string {
  return labels[status] ?? status;
}

function statusVariant(status: string): "free" | "sold_out" | "new" {
  if (status === "active") return "free";
  if (status === "paused") return "sold_out";
  return "new";
}

export function ListingsManageList({ locale }: ListingsManageListProps) {
  const t = useTranslations("vendor");
  const businessType = useBusinessType();
  const tCommon = useTranslations("common");
  const { session, loading: sessionLoading } = useSession();
  const wholesaleOnly = useSearchParams().get("wholesale") === "1";
  const [listings, setListings] = useState<ListingSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [errorKey, setErrorKey] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  const getToken = useCallback(() => session?.access_token ?? null, [session?.access_token]);
  const manageClient = useMemo(() => createManageClient(getToken), [getToken]);

  const statusLabels = useMemo(
    () => ({
      draft: t("listings.manage.status.draft"),
      active: t("listings.manage.status.active"),
      paused: t("listings.manage.status.paused"),
    }),
    [t],
  );

  const loadListings = useCallback(async () => {
    if (!session) {
      setLoading(false);
      return;
    }
    setLoading(true);
    setErrorKey(null);
    try {
      const rows = await manageClient.listListings();
      setListings(rows);
    } catch (caught) {
      setListings([]);
      setErrorKey(vendorErrorMessageKey(caught, "listingsManage"));
    } finally {
      setLoading(false);
    }
  }, [manageClient, session]);

  useEffect(() => {
    if (sessionLoading) {
      return;
    }
    if (!session) {
      setLoading(false);
      return;
    }
    void loadListings();
  }, [loadListings, reloadKey, session, sessionLoading]);

  if (sessionLoading || loading) {
    return <ListSkeleton label={t("listings.manage.loading")} />;
  }

  if (!session) {
    return (
      <VendorErrorState
        title={t("listings.errors.authRequired")}
        retryLabel={tCommon("common.retry")}
      />
    );
  }

  if (errorKey) {
    return (
      <VendorErrorState
        title={t(errorKey as "listings.manage.errors.loadFailed")}
        body={t("listings.errors.retryHint")}
        retryLabel={tCommon("common.retry")}
        onRetry={() => setReloadKey((value) => value + 1)}
      />
    );
  }

  const createListingHref = `/${locale}/listings/new`;
  const createListingCta = (
    <Link
      className="press-scale inline-flex min-h-11 w-full items-center justify-center rounded-xl bg-primary px-4 text-sm font-semibold text-[var(--primary-btn-fg)] sm:w-auto"
      href={createListingHref}
    >
      {t("listings.manage.createCta")}
    </Link>
  );

  const shown = wholesaleOnly ? listings.filter((listing) => listing.wholesale) : listings;

  return (
    <div className="flex min-w-0 w-full flex-col gap-5 pb-4">
      <VendorRouteHeader
        title={t("listings.manage.title")}
        subtitle={t("listings.manage.intro")}
        actions={
          <span className="hidden w-full min-w-0 sm:block sm:w-auto">{createListingCta}</span>
        }
      />

      <div className="min-w-0 sm:hidden">{createListingCta}</div>

      <PlanUsageCard locale={locale} refreshKey={listings.length} />

      {wholesaleOnly && listings.length > 0 ? (
        <div
          className="flex min-w-0 flex-wrap items-center justify-between gap-2 rounded-md border border-border bg-bg-2 px-3"
          data-testid="listings-wholesale-filter"
        >
          <p className="min-w-0 text-sm text-text">
            {shown.length > 0
              ? t("listings.manage.wholesaleFilter.active")
              : t("listings.manage.wholesaleFilter.empty")}
          </p>
          <Link
            className="inline-flex min-h-11 items-center text-sm font-medium text-primary underline-offset-2 hover:underline"
            href={`/${locale}/listings`}
          >
            {t("listings.manage.wholesaleFilter.showAll")}
          </Link>
        </div>
      ) : null}

      {listings.length === 0 ? (
        <div className="flex min-w-0 flex-col gap-3">
          <VendorEmptyState
            illustration="no-products"
            title={
              businessType
                ? t(`listings.emptyByType.${businessType}.title`)
                : t("listings.manage.emptyTitle")
            }
            body={
              businessType
                ? t(`listings.emptyByType.${businessType}.body`)
                : t("listings.manage.empty")
            }
          />
          <ListingTipsPanel defaultOpen />
        </div>
      ) : (
        <>
          <div className="min-w-0">
            <ListingStatusGuide />
          </div>
          <VendorGrid cols="cards">
            {shown.map((listing) => {
              const coverImage = [...(listing.images ?? [])].sort(
                (left, right) => left.position - right.position,
              )[0];
              return (
                <div
                  key={listing.id}
                  className="flex min-w-0 flex-col overflow-hidden rounded-lg border border-border p-4 shadow-sm lg:p-5"
                >
                  <div className="flex items-start gap-3">
                    {coverImage ? (
                      // The image box is always 100% wide, so this wrapper sets its size.
                      <div className="size-16 shrink-0 overflow-hidden rounded-lg border border-border">
                        <CloudinaryImage
                          publicId={coverImage.cloudinary_public_id}
                          alt={listing.title}
                          width={64}
                          ratio={1}
                        />
                      </div>
                    ) : (
                      <div className="flex size-16 shrink-0 flex-col items-center justify-center gap-1 rounded-lg border border-dashed border-border bg-bg-2 p-1 text-center">
                        <Link
                          className="text-[0.65rem] font-medium leading-tight text-primary underline-offset-2 hover:underline"
                          href={`/${locale}/listings/${listing.id}/edit#photos`}
                        >
                          {t("listings.manage.addPhotoLink")}
                        </Link>
                      </div>
                    )}
                    <div className="min-w-0 flex-1 space-y-1">
                      <p className="line-clamp-2 break-words text-sm font-medium text-text">
                        {listing.title}
                      </p>
                      <PriceBlock ngwee={listing.price_ngwee} />
                    </div>
                  </div>

                  {/* Status lives on its own full-width row so the hint never wraps in a
                      narrow column beside the thumbnail (360px phones). */}
                  <div
                    className="mt-3 flex flex-col gap-2 border-t border-border pt-3"
                    data-testid="listing-status-row"
                  >
                    <div className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1">
                      <span className="sr-only">{t("listings.manage.statusLabel")}</span>
                      <Badge
                        variant={statusVariant(listing.status)}
                        label={statusLabel(listing.status, statusLabels)}
                      />
                      <ListingProductStatusChip
                        listingStatus={listing.status}
                        productStatus={listing.product_status}
                      />
                    </div>
                    <ListingVisibilityHint
                      status={listing.status}
                      productStatus={listing.product_status}
                    />
                  </div>

                  <div className="mt-3 flex flex-col gap-2 sm:flex-row sm:flex-wrap sm:items-center sm:justify-between">
                    <p className="min-w-0 text-xs text-text-2">
                      <span className="font-medium text-text">
                        {t("listings.manage.stockLabel")}
                      </span>{" "}
                      {listing.stock_mode === "always_available"
                        ? t("listings.manage.stockAlways")
                        : t("listings.manage.stockValue", {
                            qty: listing.stock_qty ?? 0,
                          })}
                    </p>

                    {listing.stock_mode === "tracked" ? (
                      <Link
                        className="inline-flex min-h-11 w-full shrink-0 items-center justify-center rounded-md border border-border px-3 text-center text-sm sm:w-auto"
                        href={`/${locale}/listings/${listing.id}/edit#stock`}
                        aria-label={`${t("listings.manage.stock.heading")}: ${listing.title}`}
                      >
                        {t("listings.manage.stock.heading")}
                      </Link>
                    ) : null}
                  </div>

                  <Link
                    className="mt-3 inline-flex min-h-11 w-full items-center justify-center rounded-md border border-border px-4 text-sm font-medium"
                    href={`/${locale}/listings/${listing.id}/edit`}
                    aria-label={`${t("listings.manage.editCta")}: ${listing.title}`}
                  >
                    {t("listings.manage.editCta")}
                  </Link>
                </div>
              );
            })}
          </VendorGrid>
        </>
      )}
    </div>
  );
}
