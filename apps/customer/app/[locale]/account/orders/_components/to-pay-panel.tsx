"use client";

import { ApiError } from "@vergeo/config";
import { detectZambiaNetwork } from "@vergeo/config/zambia-network";
import { formatK } from "@vergeo/i18n";
import { Button } from "@vergeo/ui/src/button";
import { FormField } from "@vergeo/ui/src/form-field";
import { Input } from "@vergeo/ui/src/input";
import { LinkButton } from "@vergeo/ui/src/link-button";
import { Modal } from "@vergeo/ui/src/modal";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useId, useMemo, useState } from "react";

import {
  DEFAULT_COUNTRY_CODE,
  formatE164,
  isValidZambianMobile,
  normalizeNationalNumber,
} from "../../../(auth)/_components/auth-utils";
import { PaymentRailChoice } from "../../../(shop)/checkout/_components/payment-rail-choice";
import { resolveMomoPollOutcome } from "../../../(shop)/checkout/_lib/payment-outcome";

import { createOrdersApiClient } from "./orders-api";
import { ToPayCountdownStrip } from "./to-pay-countdown-strip";
import { groupAwaitingTotalNgwee, groupPayBy, isPayByExpired } from "./to-pay-utils";

import type { CheckoutGroup, PaymentStatusPayload } from "./orders-api";
import type { ToPayLabels } from "./to-pay-labels";
import type { MomoRail } from "../../../(shop)/checkout/_components/step-payment";

const CANCEL_MIN_MS = 60_000;
const POLL_MS = 5_000;

type ToPayPanelProps = {
  locale: string;
  accessToken: string;
  groups: CheckoutGroup[];
  labels: ToPayLabels;
  /** Test seam: minimum wait before offering cancel (defaults to 60s). */
  cancelMinMs?: number;
};

function paymentErrorMessage(error: unknown, labels: ToPayLabels["errors"]): string {
  if (!(error instanceof ApiError)) {
    return labels.generic;
  }
  switch (error.code) {
    case "checkout.invalid_payer_number":
    case "validation_error":
      return labels.invalidPhone;
    case "checkout.rail_number_mismatch":
      return labels.railMismatch;
    case "checkout.rail_zamtel":
      return labels.railZamtel;
    case "payment.in_progress":
      return labels.inFlight;
    default:
      return labels.generic;
  }
}

export function ToPayPanel({
  locale,
  accessToken,
  groups,
  labels,
  cancelMinMs = CANCEL_MIN_MS,
}: ToPayPanelProps) {
  const router = useRouter();
  const handlePayWindowExpired = useCallback(() => {
    router.refresh();
  }, [router]);
  const railGroupId = useId();
  const [nationalNumber, setNationalNumber] = useState("");
  const [rail, setRail] = useState<MomoRail>("mtn");
  const [statusByGroup, setStatusByGroup] = useState<
    Record<string, PaymentStatusPayload | undefined>
  >({});
  const [waitingSince, setWaitingSince] = useState<Record<string, number>>({});
  const [busyGroup, setBusyGroup] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [cancelTarget, setCancelTarget] = useState<string | null>(null);
  const [cancelling, setCancelling] = useState(false);

  const api = useMemo(() => createOrdersApiClient(() => accessToken), [accessToken]);

  const payerNumber = useMemo(() => {
    const normalized = normalizeNationalNumber(nationalNumber);
    if (!normalized) {
      return "";
    }
    return formatE164(DEFAULT_COUNTRY_CODE, normalized);
  }, [nationalNumber]);

  const detectedNetwork = detectZambiaNetwork(nationalNumber);
  const zamtelBlocked = detectedNetwork === "zamtel";
  const railMismatch =
    detectedNetwork !== null && detectedNetwork !== "zamtel" && detectedNetwork !== rail;
  const phoneValid = nationalNumber.trim().length > 0 && isValidZambianMobile(nationalNumber);

  const refreshStatus = useCallback(
    async (groupId: string) => {
      try {
        const status = await api.getPaymentStatus(groupId);
        setStatusByGroup((prev) => ({ ...prev, [groupId]: status }));
        const outcome = resolveMomoPollOutcome(status);
        if (outcome === "waiting") {
          setWaitingSince((prev) => (prev[groupId] ? prev : { ...prev, [groupId]: Date.now() }));
        } else {
          setWaitingSince((prev) => {
            const next = { ...prev };
            delete next[groupId];
            return next;
          });
        }
        if (outcome === "confirming") {
          router.refresh();
        }
      } catch {
        setStatusByGroup((prev) => ({ ...prev, [groupId]: undefined }));
      }
    },
    [api, router],
  );

  useEffect(() => {
    for (const group of groups) {
      void refreshStatus(group.checkout_group_id);
    }
  }, [groups, refreshStatus]);

  // Only a prompt that is still open is worth asking about again (data costs money).
  const waitingIds = Object.keys(waitingSince).sort().join(",");
  useEffect(() => {
    if (!waitingIds) {
      return;
    }
    const timer = window.setInterval(() => {
      for (const groupId of waitingIds.split(",")) {
        void refreshStatus(groupId);
      }
    }, POLL_MS);
    return () => window.clearInterval(timer);
  }, [waitingIds, refreshStatus]);

  const isWaiting = (groupId: string): boolean => {
    const status = statusByGroup[groupId];
    if (!status) {
      return false;
    }
    return resolveMomoPollOutcome(status) === "waiting";
  };

  /** An open card payment is finished on the card page; there is no phone prompt to cancel. */
  const openCardPaymentId = (groupId: string): string | null =>
    isWaiting(groupId) && statusByGroup[groupId]?.rail === "card"
      ? (statusByGroup[groupId]?.payment_id ?? null)
      : null;

  const canCancel = (groupId: string): boolean => {
    if (!isWaiting(groupId) || openCardPaymentId(groupId)) {
      return false;
    }
    const since = waitingSince[groupId];
    return typeof since === "number" && Date.now() - since >= cancelMinMs;
  };

  const payDisabled = (group: CheckoutGroup): boolean => {
    const payBy = groupPayBy(group);
    if (isPayByExpired(payBy)) {
      return true;
    }
    if (busyGroup !== null) {
      return true;
    }
    if (isWaiting(group.checkout_group_id)) {
      return true;
    }
    if (!phoneValid || zamtelBlocked || railMismatch) {
      return true;
    }
    return false;
  };

  const startPay = async (group: CheckoutGroup) => {
    if (payDisabled(group)) {
      return;
    }
    setBusyGroup(group.checkout_group_id);
    setError(null);
    try {
      await api.retryPayment({
        checkout_group_id: group.checkout_group_id,
        payer_number: payerNumber,
        rail,
      });
      router.push(`/${locale}/checkout/pending/${encodeURIComponent(group.checkout_group_id)}`);
    } catch (caught) {
      setError(paymentErrorMessage(caught, labels.errors));
      await refreshStatus(group.checkout_group_id);
      setBusyGroup(null);
    }
    // After a good start the button stays busy until the waiting page opens.
  };

  const confirmCancel = async () => {
    if (!cancelTarget) {
      return;
    }
    setCancelling(true);
    setError(null);
    try {
      await api.cancelPaymentAttempt(cancelTarget);
      setCancelTarget(null);
      await refreshStatus(cancelTarget);
    } catch (caught) {
      if (caught instanceof ApiError && caught.code === "payment.already_collected") {
        setError(labels.cancelCollected);
      } else {
        setError(labels.cancelError);
      }
    } finally {
      setCancelling(false);
    }
  };

  return (
    <div className="space-y-4" data-testid="to-pay-panel">
      {groups.map((group) => {
        const payBy = groupPayBy(group);
        const awaitingTotal = groupAwaitingTotalNgwee(group);
        const awaitingOrders = group.orders.filter((order) => order.awaiting_payment);
        const cardPaymentId = openCardPaymentId(group.checkout_group_id);
        const waiting = isWaiting(group.checkout_group_id) && !cardPaymentId;

        return (
          <article
            key={group.checkout_group_id}
            className="space-y-3 rounded border border-border bg-surface p-4 lg:p-5"
            data-testid={`to-pay-group-${group.checkout_group_id}`}
          >
            {payBy ? (
              <ToPayCountdownStrip
                payBy={payBy}
                headline={labels.countdownHeadline}
                withinLabels={labels.within}
                ariaLabelTemplate={labels.payWithinAriaLabel}
                onExpired={handlePayWindowExpired}
              />
            ) : null}

            <ul className="space-y-2">
              {awaitingOrders.map((order) => (
                <li
                  key={order.id}
                  className="flex flex-col gap-2 rounded bg-bg-2 p-3 sm:flex-row sm:items-center sm:justify-between"
                >
                  <div className="min-w-0 space-y-1">
                    <p className="text-sm font-medium text-display-ink">
                      {labels.vendorLine.replace("{vendor}", order.vendor_name)}
                    </p>
                    <p className="text-xs text-text-2">
                      {labels.itemCount.replace("{count}", String(order.item_count))}
                    </p>
                  </div>
                  <div className="flex shrink-0 flex-col items-start gap-2 sm:items-end">
                    <p className="font-mono text-sm text-display-ink">
                      {formatK(order.total_ngwee, { locale: `${locale}-ZM` })}
                    </p>
                    <Link
                      href={`/${locale}/account/orders/${order.id}`}
                      className="text-sm font-medium text-primary underline-offset-2 hover:underline"
                    >
                      {labels.viewOrder}
                    </Link>
                  </div>
                </li>
              ))}
            </ul>

            <div
              className="space-y-3 rounded-card border border-border bg-surface p-4"
              data-testid="to-pay-price-block"
            >
              <p className="text-sm text-text-2">{labels.priceTotal}</p>
              <p className="font-mono text-h3 font-semibold text-display-ink">
                {formatK(awaitingTotal, { locale: `${locale}-ZM` })}
              </p>
            </div>

            {cardPaymentId ? null : (
              <div className="space-y-3 rounded-card border border-border bg-surface p-4">
                <fieldset>
                  <legend className="mb-2 text-sm font-medium text-display-ink">
                    {labels.networkLegend}
                  </legend>
                  <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                    <PaymentRailChoice
                      name={`${railGroupId}-${group.checkout_group_id}`}
                      rail="mtn"
                      label={labels.railMtn}
                      checked={rail === "mtn"}
                      onChange={() => setRail("mtn")}
                    />
                    <PaymentRailChoice
                      name={`${railGroupId}-${group.checkout_group_id}`}
                      rail="airtel"
                      label={labels.railAirtel}
                      checked={rail === "airtel"}
                      onChange={() => setRail("airtel")}
                    />
                  </div>
                </fieldset>

                <FormField label={labels.phoneLabel} helpText={labels.phoneHelp}>
                  <Input
                    type="tel"
                    inputMode="tel"
                    autoComplete="tel-national"
                    placeholder={labels.phonePlaceholder}
                    value={nationalNumber}
                    onChange={(event) => setNationalNumber(event.target.value)}
                    data-testid="to-pay-phone"
                  />
                </FormField>
              </div>
            )}

            {waiting ? (
              <p role="status" className="text-sm text-text-2" data-testid="to-pay-in-progress">
                {labels.inProgress}
              </p>
            ) : null}

            {canCancel(group.checkout_group_id) ? (
              <button
                type="button"
                className="text-sm font-medium text-primary underline-offset-2 hover:underline"
                onClick={() => setCancelTarget(group.checkout_group_id)}
                data-testid="to-pay-cancel-prompt"
              >
                {labels.cancelPrompt}
              </button>
            ) : null}

            {cardPaymentId && !isPayByExpired(payBy) ? (
              <LinkButton
                href={`/${locale}/checkout/card/${encodeURIComponent(cardPaymentId)}?group=${encodeURIComponent(group.checkout_group_id)}`}
                variant="primary"
                size="lg"
                className="w-full"
                LinkComponent={Link}
                data-testid="to-pay-card"
              >
                {labels.payOne}
              </LinkButton>
            ) : (
              <Button
                type="button"
                size="lg"
                className="w-full"
                disabled={payDisabled(group)}
                loading={busyGroup === group.checkout_group_id}
                loadingLabel={labels.paying}
                onClick={() => void startPay(group)}
                data-testid="to-pay-pay"
              >
                {awaitingOrders.length > 1 ? labels.payAll : labels.payOne}
              </Button>
            )}
          </article>
        );
      })}

      {error ? (
        <p role="alert" className="text-sm text-danger" data-testid="to-pay-error">
          {error}
        </p>
      ) : null}

      <Modal
        open={cancelTarget !== null}
        onClose={() => setCancelTarget(null)}
        title={labels.cancelConfirmTitle}
        data-testid="to-pay-cancel-modal"
      >
        <div className="space-y-4">
          <p className="text-sm text-text-2">{labels.cancelConfirmBody}</p>
          <div className="flex flex-col gap-2 sm:flex-row sm:justify-end">
            <Button
              type="button"
              variant="secondary"
              loading={false}
              loadingLabel={labels.cancelConfirmDismiss}
              onClick={() => setCancelTarget(null)}
              data-testid="to-pay-cancel-dismiss"
            >
              {labels.cancelConfirmDismiss}
            </Button>
            <Button
              type="button"
              loading={cancelling}
              loadingLabel={labels.cancelling}
              onClick={() => void confirmCancel()}
              data-testid="to-pay-cancel-confirm"
            >
              {labels.cancelConfirmAction}
            </Button>
          </div>
        </div>
      </Modal>
    </div>
  );
}
