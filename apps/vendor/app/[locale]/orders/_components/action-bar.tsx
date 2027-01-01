"use client";

import { useSession } from "@vergeo/auth/use-session";
import { ApiError, createApiClient } from "@vergeo/config";
import { notify } from "@vergeo/ui/src/toast";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useState } from "react";

import { getApiBaseUrl } from "../../../../lib/api-base-url";
import { VENDOR_STICKY_ACTIONS_OFFSET } from "../../../../lib/vendor-chrome";
import { VendorErrorState } from "../../_components/async-state";
import { OrderDetailSkeleton } from "../../_components/vendor-skeletons";
import { formatOrderCode } from "../../_lib/order-code";
import { Badge, Button, FormField, Input, PriceBlock } from "../../listings/new/_lib/ui";
import { vendorOrderActionError } from "../_lib/order-action-error";
import { cashToCollectNgwee } from "../_lib/order-guidance";

import {
  CourierStatusCard,
  type VendorCourierDispatch,
  type VendorDeliveryResponse,
} from "./courier-status";
import { OrderNextStepCard, OrderPaymentExplainer, OrderStatusTimeline } from "./order-guidance";
import { SmartInvoiceField } from "./smart-invoice-field";

export type VendorActionName =
  "confirm" | "reject" | "pack" | "ship" | "ready_for_pickup" | "ready_for_collection";

export type OrderItemSummary = {
  id: string;
  title: string | null;
  qty: number;
  unit_price_ngwee: number;
  /** Chosen colour/size, snapshotted when the order was placed. */
  variant_options?: Array<{ group: string; value: string }>;
  variant_sku?: string | null;
};

export type OrderEventSummary = {
  id: string;
  from_status: string | null;
  to_status: string;
  note: string | null;
  created_at: string;
  actor: string | null;
};

export type OrderDetail = {
  id: string;
  status: string;
  fulfilment: string;
  cod: boolean;
  paid: boolean;
  delivery_fee_ngwee: number;
  created_at: string;
  customer_id: string;
  /** Cash orders only: the number to call before dispatch (own shop only). */
  customer_phone?: string | null;
  /** Cash orders only: phone confirmation not recorded yet, so it cannot be marked sent. */
  cash_phone_confirm_pending?: boolean;
  /** The shop takes this order's cash itself and keeps it. */
  shop_collects_cash?: boolean | null;
  items: OrderItemSummary[];
  timeline: OrderEventSummary[];
  available_actions: VendorActionName[];
};

export type OrderActionResponse = {
  order_id: string;
  from_status: string;
  to_status: string;
  event: string;
  available_actions: VendorActionName[];
};

function createOrdersClient(getToken: () => string | null | Promise<string | null>) {
  const client = createApiClient({ baseUrl: getApiBaseUrl(), getToken });

  return {
    getOrder(orderId: string): Promise<OrderDetail> {
      return client.request<OrderDetail>(`/vendor/orders/${orderId}`);
    },
    getDelivery(orderId: string): Promise<VendorDeliveryResponse> {
      return client.request<VendorDeliveryResponse>(`/vendor/orders/${orderId}/delivery`);
    },
    confirm(orderId: string): Promise<OrderActionResponse> {
      return client.request<OrderActionResponse>(`/vendor/orders/${orderId}/confirm`, {
        method: "POST",
      });
    },
    reject(orderId: string, reason: string): Promise<OrderActionResponse> {
      return client.request<OrderActionResponse>(`/vendor/orders/${orderId}/reject`, {
        method: "POST",
        body: JSON.stringify({ reason }),
      });
    },
    pack(orderId: string): Promise<OrderActionResponse> {
      return client.request<OrderActionResponse>(`/vendor/orders/${orderId}/pack`, {
        method: "POST",
      });
    },
    ship(orderId: string, trackingNote: string): Promise<OrderActionResponse> {
      return client.request<OrderActionResponse>(`/vendor/orders/${orderId}/ship`, {
        method: "POST",
        body: JSON.stringify({ tracking_note: trackingNote }),
      });
    },
    readyForPickup(orderId: string): Promise<OrderActionResponse> {
      return client.request<OrderActionResponse>(`/vendor/orders/${orderId}/ready-for-pickup`, {
        method: "POST",
      });
    },
    readyForCollection(orderId: string): Promise<OrderActionResponse> {
      return client.request<OrderActionResponse>(`/vendor/orders/${orderId}/ready-for-collection`, {
        method: "POST",
      });
    },
  };
}

type OrderActionBarProps = {
  orderId: string;
  availableActions: VendorActionName[];
  onActionComplete: (response: OrderActionResponse) => void;
  onError: (message: string) => void;
  onRefresh?: () => void;
};

const ACTION_LABEL_KEYS: Record<VendorActionName, string> = {
  confirm: "orders.actions.confirm",
  reject: "orders.actions.reject",
  pack: "orders.actions.pack",
  ship: "orders.actions.ship",
  ready_for_pickup: "orders.actions.ready_for_pickup",
  ready_for_collection: "orders.actions.ready_for_collection",
};

const ACTION_PENDING_KEYS: Record<VendorActionName, string> = {
  confirm: "orders.actions.confirming",
  reject: "orders.actions.rejecting",
  pack: "orders.actions.packing",
  ship: "orders.actions.shipping",
  ready_for_pickup: "orders.actions.markingReady",
  ready_for_collection: "orders.actions.markingReady",
};

export function OrderActionBar({
  orderId,
  availableActions,
  onActionComplete,
  onError,
  onRefresh,
}: OrderActionBarProps) {
  const t = useTranslations("vendor");
  const { session } = useSession();
  const [pendingAction, setPendingAction] = useState<VendorActionName | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionStale, setActionStale] = useState(false);
  const [expandedAction, setExpandedAction] = useState<"reject" | "ship" | null>(null);
  const [rejectReason, setRejectReason] = useState("");
  const [trackingNote, setTrackingNote] = useState("");
  const [fieldError, setFieldError] = useState<{
    field: "reject" | "ship";
    message: string;
  } | null>(null);

  const getToken = useCallback(() => session?.access_token ?? null, [session?.access_token]);
  const ordersClient = useMemo(() => createOrdersClient(getToken), [getToken]);

  if (availableActions.length === 0) {
    return null;
  }

  const runAction = async (action: VendorActionName) => {
    if (!session) {
      return;
    }
    setPendingAction(action);
    setFieldError(null);
    setActionError(null);
    setActionStale(false);
    try {
      let response: OrderActionResponse;
      switch (action) {
        case "confirm":
          response = await ordersClient.confirm(orderId);
          break;
        case "reject":
          if (!rejectReason.trim()) {
            setFieldError({
              field: "reject",
              message: t("orders.errors.reasonRequired"),
            });
            return;
          }
          response = await ordersClient.reject(orderId, rejectReason.trim());
          break;
        case "pack":
          response = await ordersClient.pack(orderId);
          break;
        case "ship":
          if (!trackingNote.trim()) {
            setFieldError({
              field: "ship",
              message: t("orders.errors.trackingRequired"),
            });
            return;
          }
          response = await ordersClient.ship(orderId, trackingNote.trim());
          break;
        case "ready_for_pickup":
          response = await ordersClient.readyForPickup(orderId);
          break;
        case "ready_for_collection":
          response = await ordersClient.readyForCollection(orderId);
          break;
      }
      setExpandedAction(null);
      setRejectReason("");
      setTrackingNote("");
      onActionComplete(response);
    } catch (error) {
      const result = vendorOrderActionError(error, {
        network: t("submitErrors.network"),
        serverFallback: t("submitErrors.serverFallback"),
        cashPhoneUnconfirmed: t("orders.errors.cashPhoneUnconfirmed"),
        forbidden: t("orders.errors.forbidden"),
        translateVendorKey: (key) => (t.has(key) ? t(key) : undefined),
      });
      setActionError(result.message);
      setActionStale(result.stale);
      onError(result.message);
      if (!result.stale && result.message === t("submitErrors.serverFallback")) {
        notify.error(result.message);
      }
    } finally {
      setPendingAction(null);
    }
  };

  const handlePrimaryClick = (action: VendorActionName) => {
    if (action === "reject") {
      setExpandedAction((current) => (current === "reject" ? null : "reject"));
      return;
    }
    if (action === "ship") {
      setExpandedAction((current) => (current === "ship" ? null : "ship"));
      return;
    }
    void runAction(action);
  };

  const decisionActions = availableActions.filter(
    (action) => action === "confirm" || action === "reject",
  );
  const stickyDecisionBar = decisionActions.length > 0;

  const rejectPanel = (
    <div className="flex flex-col gap-3 rounded-lg border border-border bg-bg-2 p-3">
      <p className="text-sm text-text-2">{t("orders.actions.rejectPrompt")}</p>
      <FormField
        label={t("orders.actions.rejectLabel")}
        id="reject-reason"
        errorMessage={fieldError?.field === "reject" ? fieldError.message : undefined}
      >
        <Input
          value={rejectReason}
          onChange={(event) => setRejectReason(event.target.value)}
          placeholder={t("orders.actions.rejectPlaceholder")}
        />
      </FormField>
      <div className="flex flex-col gap-2">
        <Button
          type="button"
          className="min-h-12 w-full text-base"
          loading={pendingAction === "reject"}
          loadingLabel={t("orders.actions.rejecting")}
          disabled={pendingAction !== null && pendingAction !== "reject"}
          onClick={() => void runAction("reject")}
        >
          {t("orders.actions.submitReject")}
        </Button>
        <Button
          type="button"
          variant="secondary"
          className="min-h-11 w-full"
          loadingLabel=""
          onClick={() => setExpandedAction(null)}
        >
          {t("orders.actions.cancel")}
        </Button>
      </div>
    </div>
  );

  const decisionButton = (action: "confirm" | "reject") => {
    const isDestructive = action === "reject";
    return (
      <div key={action} className="flex flex-col gap-1">
        <Button
          type="button"
          variant={isDestructive ? "secondary" : "primary"}
          className={
            isDestructive
              ? "min-h-12 w-full border-danger text-base text-danger"
              : "min-h-12 w-full text-base"
          }
          loading={pendingAction === action}
          loadingLabel={t(ACTION_PENDING_KEYS[action])}
          disabled={pendingAction !== null && pendingAction !== action}
          onClick={() => handlePrimaryClick(action)}
          data-testid={`vendor-order-action-${action}`}
        >
          {t(ACTION_LABEL_KEYS[action])}
        </Button>
        <p className="hidden px-1 text-xs text-text-3 lg:block">
          {t(`orders.actions.after.${action}`)}
        </p>
      </div>
    );
  };

  const decisionControls =
    expandedAction === "reject"
      ? rejectPanel
      : decisionActions.map((action) => decisionButton(action));

  return (
    <section className="flex flex-col gap-3 border-t border-border pt-4">
      <h2 className="text-sm font-semibold text-text">{t("orders.actions.heading")}</h2>

      {actionError ? (
        <div
          className="flex flex-col gap-2 rounded-lg border border-danger/30 bg-danger/5 p-3"
          role="alert"
          data-testid="vendor-order-action-error"
        >
          <p className="text-sm text-danger">{actionError}</p>
          {actionStale && onRefresh ? (
            <Button
              type="button"
              variant="secondary"
              className="min-h-11 w-full"
              loadingLabel=""
              onClick={onRefresh}
            >
              {t("orders.errors.refresh")}
            </Button>
          ) : null}
        </div>
      ) : null}

      {stickyDecisionBar ? (
        <div
          className="fixed inset-x-0 z-30 flex flex-col gap-2 border-t border-border bg-bg/95 px-[max(1rem,env(safe-area-inset-left))] py-3 backdrop-blur-sm lg:static lg:z-auto lg:border-t-0 lg:bg-transparent lg:px-0 lg:py-0 lg:backdrop-blur-none"
          style={{ bottom: VENDOR_STICKY_ACTIONS_OFFSET }}
          data-testid="vendor-order-decision-sticky"
        >
          {decisionControls}
        </div>
      ) : expandedAction === "reject" ? (
        <div className="flex flex-col gap-3">{rejectPanel}</div>
      ) : null}

      {expandedAction === "ship" ? (
        <div className="flex flex-col gap-3 rounded-lg border border-border bg-bg-2 p-3">
          <p className="text-sm text-text-2">{t("orders.actions.shipPrompt")}</p>
          <FormField
            label={t("orders.actions.shipLabel")}
            id="tracking-note"
            errorMessage={fieldError?.field === "ship" ? fieldError.message : undefined}
          >
            <Input
              value={trackingNote}
              onChange={(event) => setTrackingNote(event.target.value)}
              placeholder={t("orders.actions.shipPlaceholder")}
              data-testid="vendor-order-ship-tracking"
            />
          </FormField>
          <div className="flex flex-col gap-2">
            <Button
              type="button"
              className="min-h-12 w-full text-base"
              loading={pendingAction === "ship"}
              loadingLabel={t("orders.actions.shipping")}
              disabled={pendingAction !== null && pendingAction !== "ship"}
              onClick={() => void runAction("ship")}
              data-testid="vendor-order-ship-submit"
            >
              {t("orders.actions.submitShip")}
            </Button>
            <Button
              type="button"
              variant="secondary"
              className="min-h-11 w-full"
              loadingLabel=""
              onClick={() => setExpandedAction(null)}
            >
              {t("orders.actions.cancel")}
            </Button>
          </div>
        </div>
      ) : null}

      <div className="flex flex-col gap-2">
        {availableActions.map((action) => {
          if (expandedAction === "reject" && action === "reject") {
            return null;
          }
          if (expandedAction === "ship" && action === "ship") {
            return null;
          }
          if (stickyDecisionBar && (action === "confirm" || action === "reject")) {
            return null;
          }
          const isDestructive = action === "reject";
          return (
            <div key={action} className="flex flex-col gap-1">
              <Button
                type="button"
                variant={isDestructive ? "secondary" : "primary"}
                className={
                  isDestructive
                    ? "min-h-12 w-full border-danger text-base text-danger"
                    : "min-h-12 w-full text-base"
                }
                loading={pendingAction === action}
                loadingLabel={t(ACTION_PENDING_KEYS[action])}
                disabled={pendingAction !== null && pendingAction !== action}
                onClick={() => handlePrimaryClick(action)}
                data-testid={`vendor-order-action-${action}`}
              >
                {t(ACTION_LABEL_KEYS[action])}
              </Button>
              <p className="px-1 text-xs text-text-3">{t(`orders.actions.after.${action}`)}</p>
            </div>
          );
        })}
      </div>
    </section>
  );
}

type OrderDetailViewProps = {
  orderId: string;
  locale?: string;
};

export function OrderDetailView({ orderId, locale = "en" }: OrderDetailViewProps) {
  const t = useTranslations("vendor");
  const tCommon = useTranslations("common");
  const { session, loading: sessionLoading } = useSession();
  const [order, setOrder] = useState<OrderDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [courier, setCourier] = useState<VendorCourierDispatch | null>(null);
  const [courierEnabled, setCourierEnabled] = useState(false);

  const getToken = useCallback(() => session?.access_token ?? null, [session?.access_token]);
  const ordersClient = useMemo(() => createOrdersClient(getToken), [getToken]);

  const statusLabel = useCallback(
    (status: string, fulfilment?: string) => {
      const key =
        status === "ready" && fulfilment === "delivery"
          ? ("orders.status.readyForRider" as const)
          : (`orders.status.${status}` as const);
      try {
        return t(key);
      } catch {
        return status;
      }
    },
    [t],
  );

  const loadOrder = useCallback(async () => {
    setLoading(true);
    setCourierEnabled(false);
    try {
      const detail = await ordersClient.getOrder(orderId);
      setOrder(detail);
      setError(null);
      if (detail.fulfilment === "delivery") {
        // Courier dispatch v1 — optional; never blocks the order view.
        ordersClient
          .getDelivery(orderId)
          .then((delivery) => {
            setCourier(delivery.dispatch);
            // Only an order with its own dispatch gets a buyer handover code.
            setCourierEnabled(delivery.enabled && delivery.dispatch !== null);
          })
          .catch(() => {
            setCourier(null);
            setCourierEnabled(false);
          });
      }
    } catch (err) {
      if (err instanceof ApiError && err.status === 403) {
        setError(t("orders.errors.forbidden"));
      } else {
        setError(t("orders.errors.loadFailed"));
      }
    } finally {
      setLoading(false);
    }
  }, [orderId, ordersClient, t]);

  useEffect(() => {
    if (sessionLoading) {
      return;
    }
    if (!session) {
      setLoading(false);
      return;
    }
    void loadOrder();
  }, [loadOrder, session, sessionLoading]);

  const handleActionComplete = (response: OrderActionResponse) => {
    setOrder((current) =>
      current
        ? {
            ...current,
            status: response.to_status,
            available_actions: response.available_actions,
          }
        : current,
    );
    const successKey = `orders.success.${
      response.event === "confirm"
        ? "confirmed"
        : response.event === "reject"
          ? "rejected"
          : response.event === "start_processing"
            ? "packed"
            : response.event === "ship"
              ? "shipped"
              : response.event === "ready_for_collection"
                ? "readyForRider"
                : "ready"
    }` as const;
    setSuccess(t(successKey));
    notify.success(t(successKey));
    setError(null);
    void loadOrder();
  };

  if (sessionLoading || (loading && !order)) {
    return <OrderDetailSkeleton label={t("orders.loading")} />;
  }

  if (!session) {
    return (
      <VendorErrorState
        title={t("orders.errors.authRequired")}
        data-testid="order-detail-auth-required"
        action={
          <Link
            className="press-scale inline-flex min-h-11 items-center justify-center rounded-xl bg-primary px-4 text-sm font-semibold text-[var(--primary-btn-fg)]"
            href={`/${locale}/login`}
            data-testid="order-detail-sign-in"
          >
            {t("orders.signIn")}
          </Link>
        }
      />
    );
  }

  if (error && !order) {
    return (
      <VendorErrorState
        title={error}
        body={t("orders.errors.retryHint")}
        retryLabel={tCommon("common.retry")}
        onRetry={() => void loadOrder()}
        action={
          <Link
            className="inline-flex min-h-11 items-center text-sm font-medium text-primary"
            href={`/${locale}/orders`}
          >
            {t("orders.back")}
          </Link>
        }
      />
    );
  }

  if (!order) {
    return null;
  }

  const paymentLabel = order.cod
    ? t("orders.payment.cod")
    : order.paid
      ? t("orders.payment.paid")
      : t("orders.payment.unpaid");

  const cashDueNgwee = cashToCollectNgwee(order);
  // Nobody collects anything on a cancelled cash order.
  const cashCancelled = order.cod && order.status === "cancelled";

  const fulfilmentLabel =
    order.fulfilment === "pickup" ? t("orders.fulfilment.pickup") : t("orders.fulfilment.delivery");

  const stickyDecisionPad = order.available_actions.some(
    (action) => action === "confirm" || action === "reject",
  );

  return (
    <div className={`flex flex-col gap-5 pb-8 ${stickyDecisionPad ? "max-lg:pb-36" : ""}`.trim()}>
      <Link
        className="inline-flex min-h-11 items-center text-sm font-medium text-primary"
        href={`/${locale}/orders`}
        data-testid="vendor-order-back"
      >
        {t("orders.back")}
      </Link>
      <header className="flex flex-col gap-2">
        <h1 className="text-lg font-semibold text-text" data-testid="vendor-order-heading">
          {t("orders.detail.orderCode", { code: formatOrderCode(order.id) })}
        </h1>
        <div
          className="flex flex-wrap items-center gap-2"
          data-testid="vendor-order-status"
          data-status={order.status}
        >
          <Badge variant="public" label={statusLabel(order.status, order.fulfilment)} />
          <Badge variant="public" label={fulfilmentLabel} />
        </div>
      </header>

      <div aria-live="polite" role="status">
        {success ? (
          <p className="rounded-md bg-success/10 px-3 py-2 text-sm text-success">{success}</p>
        ) : null}
      </div>
      <div aria-live="assertive" role="alert">
        {error ? (
          <p className="rounded-md bg-danger/10 px-3 py-2 text-sm text-danger">{error}</p>
        ) : null}
      </div>

      <OrderNextStepCard locale={locale} order={order} courierDispatchEnabled={courierEnabled} />

      <section className="flex flex-col gap-2 rounded-lg border border-border p-3">
        <h2 className="text-sm font-semibold text-text">{t("orders.payment.heading")}</h2>
        <p className="text-sm font-medium text-text">{paymentLabel}</p>
        {cashCancelled ? null : (
          <OrderPaymentExplainer
            cod={order.cod}
            paid={order.paid}
            customerPhone={order.customer_phone}
            awaitingSend={
              order.fulfilment === "delivery" &&
              ["placed", "confirmed", "processing", "ready"].includes(order.status)
            }
            phoneConfirmPending={order.cash_phone_confirm_pending !== false}
            shopCollects={order.shop_collects_cash}
          />
        )}
        {cashCancelled ? null : order.cod ? (
          // The rider (or the shop at its counter) collects items + delivery fee, so lead with
          // that total; the fee alone looked like the amount due.
          <div className="flex flex-col gap-1" data-testid="vendor-order-cash-to-collect">
            <p className="text-xs text-text-2">{t("orders.payment.cashToCollect")}</p>
            <p className="text-xl font-semibold text-text">
              <PriceBlock ngwee={cashDueNgwee} />
            </p>
            {order.delivery_fee_ngwee > 0 ? (
              <p className="text-xs text-text-2">
                {t("orders.payment.includesFee")}: <PriceBlock ngwee={order.delivery_fee_ngwee} />
              </p>
            ) : null}
          </div>
        ) : order.delivery_fee_ngwee > 0 ? (
          <p className="text-sm text-text-2">
            {t("orders.payment.deliveryFee")}: <PriceBlock ngwee={order.delivery_fee_ngwee} />
          </p>
        ) : null}
      </section>

      {process.env.NEXT_PUBLIC_VENDOR_TAX_IDS_ENABLED === "true" ? (
        <SmartInvoiceField order={order} />
      ) : null}

      {courier ? <CourierStatusCard dispatch={courier} /> : null}

      <section className="flex flex-col gap-3">
        <h2 className="text-sm font-semibold text-text">{t("orders.items.heading")}</h2>
        {order.items.length === 0 ? (
          <p className="text-sm text-text-2">{t("orders.items.empty")}</p>
        ) : (
          <ul className="flex flex-col gap-3">
            {order.items.map((item) => (
              <li
                key={item.id}
                className="flex items-start justify-between gap-3 rounded-lg border border-border p-3"
              >
                <div className="min-w-0 flex-1">
                  <p className="font-medium text-text">
                    {item.title?.trim() || t("orders.items.untitledItem")}
                  </p>
                  {item.variant_options && item.variant_options.length > 0 ? (
                    <p
                      className="text-sm font-medium text-text"
                      data-testid={`vendor-order-line-variant-${item.id}`}
                    >
                      {item.variant_options
                        .map((option) =>
                          t("orders.items.variantOption", {
                            group: option.group,
                            value: option.value,
                          }),
                        )
                        .join(t("orders.items.variantSeparator"))}
                    </p>
                  ) : null}
                  {item.variant_sku ? (
                    <p className="text-xs text-text-2">
                      {t("orders.items.sku", { sku: item.variant_sku })}
                    </p>
                  ) : null}
                  <p className="text-sm text-text-2">{t("orders.items.qty", { qty: item.qty })}</p>
                </div>
                <PriceBlock ngwee={item.unit_price_ngwee * item.qty} />
              </li>
            ))}
          </ul>
        )}
      </section>

      <OrderStatusTimeline
        order={order}
        statusLabel={(status) => statusLabel(status, order.fulfilment)}
      />

      <OrderActionBar
        orderId={orderId}
        availableActions={order.available_actions}
        onActionComplete={handleActionComplete}
        onError={setError}
        onRefresh={() => void loadOrder()}
      />
    </div>
  );
}
