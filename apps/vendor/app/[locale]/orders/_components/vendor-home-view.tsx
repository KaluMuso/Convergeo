"use client";

import { useSession } from "@vergeo/auth/use-session";
import { formatK } from "@vergeo/i18n";
import { chromeClass } from "@vergeo/ui/src/chrome";
import {
  LcClipboardList,
  LcLayoutGrid,
  LcShoppingBag,
  LcTrendingUp,
} from "@vergeo/ui/src/lucide-icons";
import { StatCard } from "@vergeo/ui/src/stat-card";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useState } from "react";

import { VendorEmptyState, VendorErrorState } from "../../_components/async-state";
import { HomeTaskList } from "../../_components/home-tasks";
import { useVendorNavCapabilities } from "../../_components/vendor-nav-capabilities-context";
import { VendorGrid } from "../../_components/vendor-page";
import { VendorQuickActionGrid } from "../../_components/vendor-quick-action-grid";
import { VendorRouteHeader } from "../../_components/vendor-route-header";
import { VendorShopStatusCard } from "../../_components/vendor-shop-status";
import { DashboardSkeleton } from "../../_components/vendor-skeletons";
import { BUSINESS_TYPE_EMPTY_VARIANT, businessTypeFromArchetype } from "../../_lib/business-type";
import { buildHomeTasks, catalogueStarter } from "../../_lib/home-tasks";
import { listingWork, loadHomeWork } from "../../_lib/home-work";
import { isAuditableApproved } from "../../_lib/kyc-integrity";
import { vendorErrorMessageKey } from "../../_lib/vendor-errors";
import {
  createAnalyticsClient,
  type VendorAnalyticsSummary,
} from "../../analytics/_lib/analytics-client";
import { createEventsClient } from "../../events/_lib/events-client";
import { createManageClient } from "../../listings/[id]/edit/_lib/manage-client";
import { buildKycChecklist } from "../../onboarding/_lib/kyc-checklist";
import { createKycClient } from "../../onboarding/_lib/kyc-client";
import { createPayoutsClient, type PayoutBalances } from "../../payouts/_lib/payouts-client";
import { vendorTotalEarnedNgwee } from "../../payouts/_lib/vendor-total-earned";
import { createServicesClient } from "../../services/_lib/services-client";
import { homeKycCapabilitiesFromApplication } from "../_lib/home-kyc-capabilities";
import { isBoundByDispatchCutoff } from "../_lib/order-guidance";
import { ordersForDoThisNow } from "../_lib/queue-display-model";
import { useDashboardRefresh } from "../_lib/use-dashboard-refresh";

import { FirstWeekChecklist } from "./first-week-checklist";
import { VendorHomeModules } from "./home-modules/vendor-home-modules";
import { OrderCard } from "./order-card";
import { useDispatchCutoff } from "./order-guidance";
import {
  createOrdersQueueClient,
  readQueueCache,
  writeQueueCache,
  type VendorDashboard,
} from "./orders-queue-client";

import type { BusinessType } from "../../_lib/business-type";
import type { KycApplication } from "../../onboarding/_lib/types";

type VendorHomeViewProps = {
  locale: string;
  /** Resolved on the server; null when the business-types flag is OFF (standard home). */
  businessType?: BusinessType | null;
  questionsEnabled?: boolean;
};

export function VendorHomeView({
  locale,
  questionsEnabled = false,
  businessType: businessTypeVariant = null,
}: VendorHomeViewProps) {
  const t = useTranslations("vendor");
  const tCommon = useTranslations("common");
  const { session, loading: sessionLoading } = useSession();
  const [dashboard, setDashboard] = useState<VendorDashboard | null>(null);
  /** Saved orders are not "do this now" until a live dashboard replaces them. */
  const [actionsLive, setActionsLive] = useState(false);
  const [analyticsSummary, setAnalyticsSummary] = useState<VendorAnalyticsSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [errorKey, setErrorKey] = useState<string | null>(null);
  const [offline, setOffline] = useState(false);
  const [kycApp, setKycApp] = useState<KycApplication | null>(null);
  const [payoutMissing, setPayoutMissing] = useState<boolean | null>(null);
  const [payoutBalances, setPayoutBalances] = useState<PayoutBalances | null>(null);
  const [productsInReviewCount, setProductsInReviewCount] = useState<number | null>(null);
  const [productCount, setProductCount] = useState<number | null>(null);
  const [serviceCount, setServiceCount] = useState<number | null>(null);
  const [eventCount, setEventCount] = useState<number | null>(null);
  const [wholesaleCount, setWholesaleCount] = useState<number | null>(null);
  const cutoff = useDispatchCutoff();

  const getToken = useCallback(() => session?.access_token ?? null, [session?.access_token]);
  const queueClient = useMemo(() => createOrdersQueueClient(getToken), [getToken]);
  const kycClient = useMemo(() => createKycClient(getToken), [getToken]);
  const analyticsClient = useMemo(() => createAnalyticsClient(getToken), [getToken]);
  const payoutsClient = useMemo(() => createPayoutsClient(getToken), [getToken]);
  const manageClient = useMemo(() => createManageClient(getToken), [getToken]);
  const servicesClient = useMemo(() => createServicesClient(getToken), [getToken]);
  const eventsClient = useMemo(() => createEventsClient(getToken), [getToken]);

  const gates = useVendorNavCapabilities();
  const [work, setWork] = useState<Awaited<ReturnType<typeof loadHomeWork>>>();
  const [products, setProducts] = useState<ReturnType<typeof listingWork>>();
  const [serviceDrafts, setServiceDrafts] = useState(0);
  const [eventDrafts, setEventDrafts] = useState(0);
  useEffect(() => {
    let cancelled = false;
    setWork(undefined);
    if (getToken()) {
      void loadHomeWork(getToken, {
        questions: questionsEnabled && gates.questions,
        returns: gates.returns,
        profile: gates.profile,
      }).then((result) => {
        if (!cancelled) setWork(result);
      });
    }
    return () => {
      cancelled = true;
    };
  }, [getToken, questionsEnabled, gates.questions, gates.returns, gates.profile]);

  const load = useCallback(async () => {
    if (!session) {
      return;
    }
    setLoading(true);
    setErrorKey(null);
    try {
      // KYC and analytics only decorate the page: fetch them in parallel but never
      // hold the dashboard back while they resolve.
      void kycClient
        .getApplication()
        .catch(() => null)
        .then(setKycApp);
      void analyticsClient
        .getSummary()
        .catch(() => null)
        .then(setAnalyticsSummary);
      const data = await queueClient.getDashboard();
      setDashboard(data);
      setActionsLive(true);
      setError(null);
      setOffline(false);
      writeQueueCache({
        saved_at: new Date().toISOString(),
        dashboard: data,
        queue: data.needs_action,
      });
    } catch (caught) {
      const cached = readQueueCache();
      if (cached?.dashboard) {
        setDashboard(cached.dashboard);
        setActionsLive(false);
        setOffline(true);
        setError(null);
        setErrorKey(null);
      } else {
        setErrorKey(vendorErrorMessageKey(caught, "home"));
        setError(null);
      }
    } finally {
      setLoading(false);
    }
  }, [analyticsClient, kycClient, queueClient, session]);

  useEffect(() => {
    const cached = readQueueCache();
    if (cached?.dashboard) {
      setDashboard((current) => current ?? cached.dashboard);
    }
  }, []);

  // Orders poll on their own screen; keep this count live too (#1576).
  useDashboardRefresh(
    queueClient,
    (data) => {
      setDashboard(data);
      setActionsLive(true);
      setError(null);
      setOffline(false);
      writeQueueCache({
        saved_at: new Date().toISOString(),
        dashboard: data,
        queue: data.needs_action,
      });
    },
    Boolean(session),
  );

  useEffect(() => {
    if (sessionLoading) {
      return;
    }
    if (!session) {
      setLoading(false);
      return;
    }
    void load();
  }, [load, session, sessionLoading]);

  useEffect(() => {
    if (!session) {
      setPayoutMissing(null);
      setPayoutBalances(null);
      return;
    }
    let cancelled = false;
    void payoutsClient
      .getBalances()
      .then((balances) => {
        if (cancelled) {
          return;
        }
        setPayoutBalances(balances);
        const msisdn = balances.payout_msisdn?.trim() ?? "";
        setPayoutMissing(msisdn.length === 0);
      })
      .catch(() => {
        if (!cancelled) {
          setPayoutMissing(null);
          setPayoutBalances(null);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [payoutsClient, session]);

  useEffect(() => {
    if (!session?.access_token) {
      setProductsInReviewCount(null);
      return;
    }
    let cancelled = false;
    void manageClient
      .countInReview()
      .then((count) => {
        if (cancelled) {
          return;
        }
        setProductsInReviewCount(count);
      })
      .catch(() => {
        if (!cancelled) {
          setProductsInReviewCount(null);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [manageClient, session?.access_token]);

  useEffect(() => {
    if (!session?.access_token) {
      setProducts(undefined);
      setProductCount(null);
      setWholesaleCount(null);
      return;
    }
    let cancelled = false;
    void manageClient
      .listListings()
      .then((listings) => {
        if (cancelled) {
          return;
        }
        const live = listings.filter((row) => row.status === "active" || row.status === "paused");
        setProducts(listingWork(listings));
        setProductCount(live.length);
        setWholesaleCount(listings.filter((row) => row.wholesale && row.status !== "draft").length);
      })
      .catch(() => {
        if (!cancelled) {
          setProducts(undefined);
          setProductCount(null);
          setWholesaleCount(null);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [manageClient, session?.access_token]);

  useEffect(() => {
    if (!session?.access_token) {
      setServiceDrafts(0);
      setServiceCount(null);
      return;
    }
    let cancelled = false;
    void servicesClient
      .listServices()
      .then((result) => {
        if (cancelled) {
          return;
        }
        const items = result.items.filter((row) => row.status !== "draft");
        setServiceDrafts(result.items.length - items.length);
        setServiceCount(items.length);
      })
      .catch(() => {
        if (!cancelled) {
          setServiceDrafts(0);
          setServiceCount(null);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [servicesClient, session?.access_token]);

  useEffect(() => {
    if (!session?.access_token) {
      setEventDrafts(0);
      setEventCount(null);
      return;
    }
    let cancelled = false;
    void eventsClient
      .listEvents()
      .then((result) => {
        if (cancelled) {
          return;
        }
        setEventDrafts(result.items.filter((row) => row.status === "draft").length);
        setEventCount(result.items.length);
      })
      .catch(() => {
        if (!cancelled) {
          setEventDrafts(0);
          setEventCount(null);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [eventsClient, session?.access_token]);

  if (sessionLoading || (loading && !dashboard)) {
    return <DashboardSkeleton label={t("home.loading")} />;
  }

  if (!session) {
    return (
      <VendorErrorState
        title={t("home.errors.authRequired")}
        retryLabel={tCommon("common.retry")}
      />
    );
  }

  const actionsReady = actionsLive || offline;
  const actionOrders = ordersForDoThisNow(actionsReady ? (dashboard?.needs_action ?? []) : []);
  // The card list is a preview (the API sends at most 10). The count is the whole queue.
  const needsCount = actionsReady
    ? (dashboard?.queue_counts.needs_action ?? actionOrders.length)
    : null;
  const customersPaidTodayNgwee = dashboard?.takings_ngwee ?? 0;
  const itemValueNgwee = analyticsSummary?.gmv_ngwee;
  const earnedNgwee = payoutBalances !== null ? vendorTotalEarnedNgwee(payoutBalances) : null;

  const kycApproved = kycApp
    ? isAuditableApproved({
        kyc_tier: kycApp.kyc_tier,
        kyc_status: kycApp.kyc_status,
        kyc_record_id: kycApp.kyc_record_id,
        kyc_record_status: kycApp.kyc_record_status,
      })
    : false;
  // Home must agree with the stricter auditable check (tier + record status).
  const checklistOverall = kycApp ? buildKycChecklist(kycApp).overall : null;
  const kycOverall = checklistOverall === "approved" && !kycApproved ? "pending" : checklistOverall;
  const waitingOrders = actionOrders;
  const hasDeliveryWaiting = waitingOrders.some((order) => isBoundByDispatchCutoff(order));

  // Prefer the strategy operating archetype. Fall back to the legacy merchandise
  // category for vendors onboarded before that dimension was collected.
  const businessArchetype = dashboard?.business_archetype ?? null;
  const category = dashboard?.archetype ?? null;
  const homeKycCapabilities = homeKycCapabilitiesFromApplication(kycApp);
  let businessType: string | null = null;
  switch (businessArchetype) {
    case "market_trader":
      businessType = t("home.businessArchetypes.market_trader");
      break;
    case "registered_retailer":
      businessType = t("home.businessArchetypes.registered_retailer");
      break;
    case "service_professional":
      businessType = t("home.businessArchetypes.service_professional");
      break;
    case "manufacturer":
      businessType = t("home.businessArchetypes.manufacturer");
      break;
    case "importer_wholesaler":
      businessType = t("home.businessArchetypes.importer_wholesaler");
      break;
    case "event_organiser":
      businessType = t("home.businessArchetypes.event_organiser");
      break;
    case "transporter":
      businessType = t("home.businessArchetypes.transporter");
      break;
    case "institution":
      businessType = t("home.businessArchetypes.institution");
      break;
  }
  if (businessType === null) {
    switch (category) {
      case "electronics":
        businessType = t("home.businessTypes.electronics");
        break;
      case "home":
        businessType = t("home.businessTypes.home");
        break;
      case "fashion_beauty":
        businessType = t("home.businessTypes.fashion_beauty");
        break;
      case "services":
        businessType = t("home.businessTypes.services");
        break;
      case "groceries":
        businessType = t("home.businessTypes.groceries");
        break;
      case "other":
        businessType = t("home.businessTypes.other");
        break;
      default:
        businessType = null;
    }
  }

  const sellerType =
    businessTypeVariant ??
    businessTypeFromArchetype(businessArchetype) ??
    (category === "services" ? "service_provider" : dashboard ? "shop" : null);
  const starter = sellerType
    ? catalogueStarter(
        sellerType,
        {
          products: productCount === null ? null : productCount + (products?.drafts ?? 0),
          services: serviceCount === null ? null : serviceCount + serviceDrafts,
          events: eventCount,
        },
        gates,
        work?.profileComplete,
      )
    : undefined;
  const tasks = buildHomeTasks({
    starter: starter === "bookingsClosed" ? undefined : starter,
    kycOverall,
    needsActionCount: gates.orders ? (needsCount ?? 0) : 0,
    hasDeliveryWaiting,
    cutoff,
    work: {
      ...work,
      ...(gates.listings ? products : {}),
      serviceDrafts: gates.services ? serviceDrafts : 0,
      eventDrafts: gates.events ? eventDrafts : 0,
    },
    profile: work?.profile,
    payoutMissing: gates.payouts && payoutMissing,
    productsInReviewCount: gates.listings ? (productsInReviewCount ?? 0) : 0,
  });

  const taskList = (
    <HomeTaskList
      bookingsClosed={starter === "bookingsClosed"}
      locale={locale}
      tasks={tasks}
      incomplete={
        !work ||
        work.incomplete ||
        !dashboard ||
        (gates.listings && (!products || productsInReviewCount === null)) ||
        (gates.payouts && payoutMissing === null) ||
        !kycApp ||
        (gates.services && serviceCount === null) ||
        (gates.events && eventCount === null)
      }
    />
  );
  if (errorKey && !dashboard) {
    return (
      <>
        {taskList}
        <VendorErrorState
          title={t(errorKey as "home.errors.loadFailed")}
          body={t("home.errors.retryHint")}
          retryLabel={tCommon("common.retry")}
          onRetry={() => void load()}
        />
      </>
    );
  }

  const shopLive = kycApproved;

  return (
    <div className="flex min-w-0 max-w-full flex-col gap-4 overflow-x-clip pb-4">
      <VendorRouteHeader title={t("home.title")} subtitle={t("home.eyebrow")} />

      <VendorQuickActionGrid locale={locale} kycCapabilities={homeKycCapabilities} />

      <VendorShopStatusCard
        shopLive={shopLive}
        idVerified={kycApproved}
        payoutSet={payoutMissing === null ? null : !payoutMissing}
      />

      {businessTypeVariant ? (
        <FirstWeekChecklist
          hideProfile={work?.profileComplete !== false}
          today={tasks}
          locale={locale}
          type={businessTypeVariant}
        />
      ) : null}

      <VendorGrid cols="stats">
        <StatCard
          label={t("home.takings.label")}
          value={formatK(customersPaidTodayNgwee)}
          icon={<LcTrendingUp className="size-5" duotone aria-hidden />}
          iconHue="teal"
          delta={
            customersPaidTodayNgwee > 0
              ? { text: t("home.stats.live"), trend: "up" }
              : { text: t("home.stats.quiet"), trend: "neutral" }
          }
          data-testid="vendor-home-stat-customers-paid"
        />
        <StatCard
          label={t("home.needsAction.heading")}
          value={needsCount === null ? "—" : String(needsCount)}
          icon={<LcClipboardList className="size-5" duotone aria-hidden />}
          iconHue="orange"
          delta={
            needsCount === null
              ? undefined
              : needsCount > 0
                ? { text: t("home.stats.actionNeeded"), trend: "down" }
                : { text: t("home.stats.caughtUp"), trend: "up" }
          }
        />
        <StatCard
          label={analyticsSummary ? t("home.analytics.views") : t("home.analytics.orders")}
          value={analyticsSummary ? analyticsSummary.total_views.toLocaleString() : "—"}
          icon={<LcLayoutGrid className="size-5" duotone aria-hidden />}
          iconHue={analyticsSummary ? "blue" : "slate"}
        />
        <StatCard
          label={t("home.analytics.gmv")}
          value={itemValueNgwee !== undefined ? formatK(itemValueNgwee) : "—"}
          icon={<LcShoppingBag className="size-5" duotone aria-hidden />}
          iconHue={itemValueNgwee !== undefined ? "green" : "slate"}
          data-testid="vendor-home-stat-item-value"
        />
        <StatCard
          label={t("home.analytics.earn")}
          value={earnedNgwee !== null ? formatK(earnedNgwee) : "—"}
          icon={<LcTrendingUp className="size-5" duotone aria-hidden />}
          iconHue={earnedNgwee !== null ? "purple" : "slate"}
          data-testid="vendor-home-stat-you-earn"
        />
      </VendorGrid>

      {offline ? (
        <p className="rounded-md bg-warning/10 px-3 py-2 text-sm text-text" role="status">
          {t("home.offlineNotice")}
        </p>
      ) : null}
      {error ? (
        <p className="text-sm text-danger" role="alert">
          {error}
        </p>
      ) : null}

      <VendorGrid cols="two">
        {taskList}

        <section className="flex flex-col gap-3">
          <div className="flex min-w-0 items-center justify-between gap-2">
            <h2 className="mb-2 min-w-0 text-lg font-semibold text-text">
              {t("home.needsAction.heading")}
            </h2>
            {needsCount !== null && needsCount > 0 ? (
              <span className="rounded-full bg-danger/10 px-2 py-0.5 text-xs font-medium text-danger">
                {needsCount}
              </span>
            ) : null}
          </div>

          {!actionsReady ? (
            <p className="text-sm text-text-2" role="status">
              {t("home.loading")}
            </p>
          ) : actionOrders.length === 0 ? (
            <VendorEmptyState
              title={
                businessTypeVariant
                  ? t(
                      `home.needsAction.emptyByType.${BUSINESS_TYPE_EMPTY_VARIANT[businessTypeVariant]}.title`,
                    )
                  : t("home.needsAction.emptyTitle")
              }
              body={
                businessTypeVariant
                  ? t(
                      `home.needsAction.emptyByType.${BUSINESS_TYPE_EMPTY_VARIANT[businessTypeVariant]}.body`,
                    )
                  : t("home.needsAction.empty")
              }
            />
          ) : (
            <ul className="flex flex-col gap-3">
              {actionOrders.map((order) => (
                <OrderCard
                  key={order.id}
                  locale={locale}
                  order={order}
                  onError={setError}
                  onUpdated={() => void load()}
                  onRefresh={() => void load()}
                />
              ))}
            </ul>
          )}
        </section>
      </VendorGrid>

      <VendorHomeModules
        locale={locale}
        kycCapabilities={homeKycCapabilities}
        counts={{
          products: productCount,
          services: serviceCount,
          events: eventCount,
          wholesale: wholesaleCount,
        }}
      />

      <section
        className={`sticky bottom-[calc(4rem+env(safe-area-inset-bottom,0px)+0.5rem)] z-10 grid min-w-0 max-w-full grid-cols-1 gap-2 py-3 ${chromeClass("bottom", { mobileOnly: true })} lg:static lg:py-0`}
      >
        <Link
          className="press-scale inline-flex min-h-12 items-center justify-center rounded-xl bg-primary px-4 text-base font-semibold text-[var(--primary-btn-fg)] shadow-1"
          href={`/${locale}/orders`}
        >
          {t("home.actions.openQueue")}
        </Link>
        <Link
          className="press-scale inline-flex min-h-11 items-center justify-center rounded-xl border border-border bg-surface px-4 text-sm font-medium text-text"
          href={`/${locale}/orders?status=placed`}
        >
          {t("home.actions.confirmOrders")}
        </Link>
      </section>
    </div>
  );
}
