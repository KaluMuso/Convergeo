"use client";

import { useSession } from "@vergeo/auth/use-session";
import { ApiError } from "@vergeo/config";
import { useVisiblePolling } from "@vergeo/ui/src/use-visible-polling";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { VendorEmptyState, VendorErrorState } from "../../_components/async-state";
import { VendorGrid } from "../../_components/vendor-page";
import { VendorRouteHeader } from "../../_components/vendor-route-header";
import { ListSkeleton } from "../../_components/vendor-skeletons";
import { isBoundByDispatchCutoff } from "../_lib/order-guidance";
import {
  filterVendorQueueByStatus,
  vendorQueueCounts,
  visibleVendorQueueOrders,
  type VendorQueueStatusFilter,
} from "../_lib/queue-display-model";

import { OrderCard } from "./order-card";
import { DispatchCutoffBanner, useDispatchCutoff } from "./order-guidance";
import {
  createOrdersQueueClient,
  readQueueCache,
  writeQueueCache,
  type OrderQueueItem,
} from "./orders-queue-client";

type PullToRefreshListProps = {
  children: React.ReactNode;
  onRefresh: () => Promise<void>;
  label: string;
};

const QUEUE_POLL_MS = 30_000;

export function PullToRefreshList({ children, onRefresh, label }: PullToRefreshListProps) {
  const [pulling, setPulling] = useState(false);
  const startY = useRef(0);

  return (
    <div
      className="flex flex-1 flex-col"
      onTouchStart={(event) => {
        if (window.scrollY <= 0) {
          startY.current = event.touches[0]?.clientY ?? 0;
        }
      }}
      onTouchMove={(event) => {
        if (startY.current <= 0) {
          return;
        }
        const delta = (event.touches[0]?.clientY ?? 0) - startY.current;
        if (delta > 72) {
          setPulling(true);
        }
      }}
      onTouchEnd={() => {
        if (pulling) {
          void onRefresh().finally(() => setPulling(false));
        }
        startY.current = 0;
        setPulling(false);
      }}
    >
      {pulling ? <p className="py-2 text-center text-xs text-text-3">{label}</p> : null}
      {children}
    </div>
  );
}

type OrdersQueueViewProps = {
  locale: string;
  initialStatus?: string;
};

export function OrdersQueueView({ locale, initialStatus = "needs_action" }: OrdersQueueViewProps) {
  const t = useTranslations("vendor");
  const tCommon = useTranslations("common");
  const { session, loading: sessionLoading } = useSession();
  const cutoff = useDispatchCutoff();
  const [statusFilter, setStatusFilter] = useState<VendorQueueStatusFilter>(
    (initialStatus as VendorQueueStatusFilter) || "needs_action",
  );
  const [orders, setOrders] = useState<OrderQueueItem[]>([]);
  const [counts, setCounts] = useState<Record<string, number>>({});
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // Why the list on screen is the saved copy: no connection, or the server refused.
  const [offline, setOffline] = useState<false | "network" | "server">(false);
  const [newOrderCount, setNewOrderCount] = useState(0);
  const seenPlacedRef = useRef<Set<string> | null>(null);

  const getToken = useCallback(() => session?.access_token ?? null, [session?.access_token]);
  const queueClient = useMemo(() => createOrdersQueueClient(getToken), [getToken]);

  const load = useCallback(
    async (opts?: { background?: boolean }) => {
      if (!session) {
        return;
      }
      if (opts?.background) {
        setRefreshing(true);
      } else {
        setLoading(true);
      }
      try {
        const [dashboard, queueAll] = await Promise.all([
          queueClient.getDashboard(),
          queueClient.listQueue("all"),
        ]);
        const visible = visibleVendorQueueOrders(queueAll);
        const placedIds = new Set(
          visible.filter((order) => order.status === "placed").map((order) => order.id),
        );
        // First load only seeds the set; later polls alert on ids not seen before.
        if (seenPlacedRef.current) {
          const seen = seenPlacedRef.current;
          const fresh = [...placedIds].filter((id) => !seen.has(id)).length;
          if (fresh > 0) {
            setNewOrderCount((n) => n + fresh);
          }
        }
        seenPlacedRef.current = placedIds;
        const queue = filterVendorQueueByStatus(visible, statusFilter);
        setOrders(queue);
        setCounts(vendorQueueCounts(visible));
        setError(null);
        setOffline(false);
        writeQueueCache({
          saved_at: new Date().toISOString(),
          dashboard,
          queue: visible,
        });
      } catch (caught: unknown) {
        const noConnection =
          caught instanceof ApiError && (caught.code === "network_error" || caught.status === 0);
        const cached = readQueueCache();
        if (cached?.queue) {
          const visible = visibleVendorQueueOrders(cached.queue);
          setOrders(filterVendorQueueByStatus(visible, statusFilter));
          setCounts(vendorQueueCounts(visible));
          setOffline(noConnection ? "network" : "server");
          setError(null);
        } else {
          setError(t("queue.errors.loadFailed"));
        }
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [queueClient, session, statusFilter, t],
  );

  useEffect(() => {
    const cached = readQueueCache();
    if (cached?.queue) {
      const visible = visibleVendorQueueOrders(cached.queue);
      setOrders(filterVendorQueueByStatus(visible, statusFilter));
      setCounts(vendorQueueCounts(visible));
    }
  }, [statusFilter]);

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

  // Pick up new orders and status changes without a manual pull-to-refresh.
  useVisiblePolling(() => load({ background: true }), QUEUE_POLL_MS, Boolean(session));

  const filters = [
    { key: "needs_action", label: t("queue.filters.needsAction") },
    { key: "placed", label: t("queue.filters.placed") },
    { key: "confirmed", label: t("queue.filters.confirmed") },
    { key: "processing", label: t("queue.filters.processing") },
    { key: "all", label: t("queue.filters.all") },
  ] as const;

  const handleUpdated = () => {
    void load({ background: true });
  };

  if (sessionLoading || (loading && orders.length === 0)) {
    return <ListSkeleton label={t("queue.loading")} />;
  }

  if (error && orders.length === 0) {
    return (
      <VendorErrorState
        title={error}
        body={t("queue.errors.retryHint")}
        retryLabel={tCommon("common.retry")}
        onRetry={() => void load()}
      />
    );
  }

  const hasCutoffBoundOrder = orders.some((order) => isBoundByDispatchCutoff(order));

  return (
    <PullToRefreshList
      label={t("queue.pullToRefresh")}
      onRefresh={() => load({ background: true })}
    >
      <div className="flex flex-col gap-5 pb-4">
        <VendorRouteHeader title={t("queue.title")} subtitle={t("queue.intro")} />

        {hasCutoffBoundOrder ? <DispatchCutoffBanner cutoff={cutoff} /> : null}

        {offline ? (
          <p className="rounded-md bg-warning/10 px-3 py-2 text-sm text-text" role="status">
            {t(offline === "server" ? "queue.staleNotice" : "queue.offlineNotice")}
          </p>
        ) : null}
        {error ? (
          <p className="text-sm text-danger" role="alert">
            {error}
          </p>
        ) : null}
        <div aria-live="polite" role="status">
          {newOrderCount > 0 ? (
            <button
              type="button"
              data-testid="new-order-alert"
              className="rounded-md bg-success/10 px-3 py-2 text-left text-sm font-medium text-text"
              onClick={() => {
                setNewOrderCount(0);
                setStatusFilter("needs_action");
              }}
            >
              {t("queue.newOrderAlert", { count: newOrderCount })}
            </button>
          ) : null}
        </div>
        {refreshing ? <p className="text-xs text-text-3">{t("queue.refreshing")}</p> : null}

        <div className="flex gap-2 overflow-x-auto pb-1">
          {filters.map((filter) => {
            const active = statusFilter === filter.key;
            const badge = counts[filter.key];
            return (
              <button
                key={filter.key}
                type="button"
                className={`min-h-11 shrink-0 rounded-full border px-3 text-sm font-medium ${
                  active
                    ? "border-primary bg-primary text-[var(--primary-btn-fg)]"
                    : "border-border bg-surface text-text"
                }`}
                aria-pressed={active}
                onClick={() => setStatusFilter(filter.key as VendorQueueStatusFilter)}
              >
                {filter.label}
                {typeof badge === "number" && badge > 0 ? ` (${badge})` : ""}
              </button>
            );
          })}
        </div>

        {orders.length === 0 ? (
          statusFilter === "needs_action" ? (
            <VendorEmptyState
              illustration="no-orders"
              title={t("queue.emptyNeedsAction.title")}
              body={t("queue.emptyNeedsAction.body")}
              action={
                <Link
                  className="inline-flex min-h-11 items-center text-sm font-medium text-primary"
                  href={`/${locale}`}
                >
                  {t("queue.emptyCta")}
                </Link>
              }
              data-testid="vendor-queue-empty"
            />
          ) : (
            <VendorEmptyState
              illustration="no-orders"
              title={t("queue.emptyFiltered.title")}
              body={t("queue.emptyFiltered.body")}
              action={
                <button
                  type="button"
                  className="inline-flex min-h-11 items-center text-sm font-medium text-primary"
                  onClick={() => setStatusFilter("needs_action")}
                >
                  {t("queue.emptyFiltered.cta")}
                </button>
              }
              data-testid="vendor-queue-empty"
            />
          )
        ) : (
          <VendorGrid cols="cards" as="ul">
            {orders.map((order) => (
              <OrderCard
                key={order.id}
                locale={locale}
                order={order}
                onError={setError}
                onUpdated={handleUpdated}
                onRefresh={() => void load({ background: true })}
              />
            ))}
          </VendorGrid>
        )}
      </div>
    </PullToRefreshList>
  );
}
