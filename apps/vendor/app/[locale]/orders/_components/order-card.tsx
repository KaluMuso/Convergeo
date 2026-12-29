"use client";

import { useSession } from "@vergeo/auth/use-session";
import { formatK } from "@vergeo/i18n";
import { BottomSheet } from "@vergeo/ui/src/bottom-sheet";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useCallback, useMemo, useState } from "react";

import {
  Button,
  FormField,
  Input,
  orderStatusTone,
  PriceBlock,
  StatusChip,
} from "../../listings/new/_lib/ui";
import { vendorOrderActionError } from "../_lib/order-action-error";

import { OrderNextStepHint } from "./order-guidance";
import { createOrdersQueueClient, type OrderQueueItem } from "./orders-queue-client";

import type { OrderActionResponse, VendorActionName } from "./action-bar";

const CARD_ACTIONS: VendorActionName[] = [
  "confirm",
  "pack",
  "ready_for_collection",
  "ship",
  "ready_for_pickup",
];

function primaryCardAction(actions: VendorActionName[]): VendorActionName | null {
  for (const action of CARD_ACTIONS) {
    if (actions.includes(action)) {
      return action;
    }
  }
  return null;
}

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

type OrderCardProps = {
  locale: string;
  order: OrderQueueItem;
  onUpdated: (response: OrderActionResponse) => void;
  onError: (message: string) => void;
  onRefresh?: () => void;
};

export function OrderCard({ locale, order, onUpdated, onError, onRefresh }: OrderCardProps) {
  const t = useTranslations("vendor");
  const { session } = useSession();
  const [pending, setPending] = useState(false);
  const [sheetAction, setSheetAction] = useState<VendorActionName | null>(null);
  const [trackingNote, setTrackingNote] = useState("");
  const [sheetError, setSheetError] = useState<string | null>(null);
  const [sheetStale, setSheetStale] = useState(false);

  const getToken = useCallback(() => session?.access_token ?? null, [session?.access_token]);
  const queueClient = useMemo(() => createOrdersQueueClient(getToken), [getToken]);

  const action = primaryCardAction(order.available_actions);

  const statusLabel = (() => {
    const key =
      order.status === "ready" && order.fulfilment === "delivery"
        ? ("orders.status.readyForRider" as const)
        : (`orders.status.${order.status}` as const);
    try {
      return t(key);
    } catch {
      return order.status;
    }
  })();

  const runAction = async (nextAction: VendorActionName) => {
    if (!session) {
      return;
    }
    setPending(true);
    setSheetError(null);
    setSheetStale(false);
    try {
      let response: OrderActionResponse;
      switch (nextAction) {
        case "confirm":
          response = await queueClient.confirm(order.id);
          break;
        case "pack":
          response = await queueClient.pack(order.id);
          break;
        case "ship":
          if (!trackingNote.trim()) {
            setSheetError(t("orders.errors.trackingRequired"));
            return;
          }
          response = await queueClient.ship(order.id, trackingNote.trim());
          break;
        case "ready_for_pickup":
          response = await queueClient.readyForPickup(order.id);
          break;
        case "ready_for_collection":
          response = await queueClient.readyForCollection(order.id);
          break;
        default:
          return;
      }
      setSheetAction(null);
      setTrackingNote("");
      onUpdated(response);
    } catch (error) {
      const result = vendorOrderActionError(error, {
        network: t("submitErrors.network"),
        serverFallback: t("submitErrors.serverFallback"),
        cashPhoneUnconfirmed: t("orders.errors.cashPhoneUnconfirmed"),
        forbidden: t("orders.errors.forbidden"),
        translateVendorKey: (key) => {
          try {
            return t(key as "orders.errors.invalidTransition");
          } catch {
            return undefined;
          }
        },
      });
      setSheetError(result.message);
      setSheetStale(result.stale);
      onError(result.message);
    } finally {
      setPending(false);
    }
  };

  const openSheet = (nextAction: VendorActionName) => {
    setSheetError(null);
    setSheetAction(nextAction);
  };

  const closeSheet = () => {
    if (!pending) {
      setSheetAction(null);
      setSheetError(null);
    }
  };

  return (
    <li className="rounded-xl border border-border bg-surface p-3 shadow-sm">
      <div className="flex items-start gap-3">
        <Link
          className="min-w-0 flex-1"
          href={`/${locale}/orders/${order.id}`}
          data-testid="vendor-order-card-link"
          data-order-id={order.id}
          data-order-status={order.status}
        >
          <div className="flex min-w-0 items-start gap-2">
            <p className="min-w-0 flex-1 truncate text-sm font-semibold text-text">
              {order.preview_title}
            </p>
            <StatusChip
              className="shrink-0"
              tone={orderStatusTone(order.status)}
              label={statusLabel}
            />
          </div>
          <p className="mt-1 text-xs text-text-3">
            {t("queue.card.items", { count: order.item_count })}
          </p>
          <OrderNextStepHint order={order} />
          <div className="mt-1 text-sm font-medium text-text">
            <PriceBlock ngwee={order.total_ngwee} />
          </div>
        </Link>

        {action ? (
          <Button
            type="button"
            className="min-h-12 min-w-[5.5rem] shrink-0 px-3 text-sm"
            loading={pending}
            loadingLabel={t(ACTION_PENDING_KEYS[action])}
            onClick={() => openSheet(action)}
          >
            {t(ACTION_LABEL_KEYS[action])}
          </Button>
        ) : null}
      </div>

      {sheetAction ? (
        <BottomSheet
          open
          onClose={closeSheet}
          title={t(`queue.sheet.titles.${sheetAction}`)}
          data-testid="vendor-order-sheet"
        >
          <p className="text-sm text-text-2">
            {t("queue.sheet.body", {
              title: order.preview_title,
              amount: formatK(order.total_ngwee),
            })}
          </p>

          {sheetAction === "ship" ? (
            <div className="mt-3">
              <FormField
                label={t("orders.actions.shipLabel")}
                id={`tracking-${order.id}`}
                errorMessage={sheetError ?? undefined}
              >
                <Input
                  value={trackingNote}
                  onChange={(event) => setTrackingNote(event.target.value)}
                  placeholder={t("orders.actions.shipPlaceholder")}
                />
              </FormField>
            </div>
          ) : null}

          {sheetError && sheetAction !== "ship" ? (
            <div
              className="mt-3 flex flex-col gap-2"
              role="alert"
              data-testid="vendor-order-sheet-error"
            >
              <p className="text-sm text-danger">{sheetError}</p>
              {sheetStale && onRefresh ? (
                <Button
                  type="button"
                  variant="secondary"
                  className="min-h-11 w-full"
                  loadingLabel=""
                  onClick={() => {
                    closeSheet();
                    onRefresh();
                  }}
                >
                  {t("orders.errors.refresh")}
                </Button>
              ) : null}
            </div>
          ) : null}

          <div className="mt-4 flex flex-col gap-2">
            <Button
              type="button"
              className="min-h-12 w-full text-base"
              loading={pending}
              loadingLabel={t(ACTION_PENDING_KEYS[sheetAction])}
              onClick={() => void runAction(sheetAction)}
            >
              {t("queue.sheet.confirm")}
            </Button>
            <Button
              type="button"
              variant="secondary"
              className="min-h-11 w-full"
              loadingLabel=""
              disabled={pending}
              onClick={closeSheet}
            >
              {t("queue.sheet.cancel")}
            </Button>
          </div>
        </BottomSheet>
      ) : null}
    </li>
  );
}
