"use client";

import { ApiError, createApiClient } from "@vergeo/config";
import { formatK } from "@vergeo/i18n";
import { Button } from "@vergeo/ui/src/button";
import { FormField } from "@vergeo/ui/src/form-field";
import { Input } from "@vergeo/ui/src/input";
import { Radio } from "@vergeo/ui/src/radio";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from "react";

import { getApiBaseUrl } from "../../../../../lib/api-base-url";
import {
  type AddressType,
  type DeliveryPromise,
  deliveryPromise,
} from "../../../../../lib/delivery-estimate";
import { isOverPilotOrderCap, pilotOrderLimitMessage } from "../../../../../lib/pilot-order-cap";
import { commonOpenDays, shopConfirmsDay } from "../../../../../lib/shop-open-days";
import { PilotOrderCapNotice } from "../../_components/pilot-order-cap-notice";

import { AreaPicker, type DeliveryArea } from "./area-picker";
import { CheckoutStickyActions } from "./checkout-sticky-actions";
import { ReservationCountdown } from "./reservation-countdown";

import type {
  CheckoutSession,
  CountdownLabels,
  FulfilmentGroupResult,
  FulfilmentGuideLabels,
  FulfilmentStepLabels,
  FulfilmentTotals,
  GroupChoice,
} from "./step-fulfilment";

import { checkoutStepHeadingProps } from "@/lib/focus-checkout-step";
import { formatPickupHours } from "@/lib/pickup-hours";

type ApiPromise = {
  day: DeliveryPromise["day"];
  date: string;
  window_start: string;
  window_end: string;
};

/** "12:00–14:30 today" style copy; null when the labels predate the promise keys. */
export function promiseCopy(
  promise: DeliveryPromise,
  guide: FulfilmentGuideLabels | undefined,
  formatDate: (isoDate: string) => string,
): string | null {
  const template =
    promise.day === "today"
      ? guide?.promiseTodayTemplate
      : promise.day === "tomorrow"
        ? guide?.promiseTomorrowTemplate
        : guide?.promiseLaterTemplate;
  if (!template) return null;
  return template
    .replace("{start}", promise.windowStart)
    .replace("{end}", promise.windowEnd)
    .replace("{date}", formatDate(promise.date));
}

type StepFulfilmentProps = {
  locale: string;
  session: CheckoutSession;
  accessToken: string;
  labels: FulfilmentStepLabels;
  countdownLabels: CountdownLabels;
  reservationExpiredMessage: string;
  cartPath: string;
  /**
   * Called when the server says the reservation is gone. Returns true when the
   * shell recovered by starting a fresh checkout (the session was replaced while
   * its timer still had time left), so the buyer is not sent to the cart.
   */
  onSessionLost?: () => boolean;
  onComplete?: (totals: FulfilmentTotals) => void;
  pilotMaxOrderNgwee?: number | null;
};

/**
 * First route the buyer can actually use: delivery when the shop offers it, else pickup.
 * `delivery_eligible` is the retired free-delivery flag (the API no longer sets it), so it
 * must not decide anything here: delivery is priced by the buyer's area at the next step.
 */
export function defaultFulfilment(group: {
  delivery_eligible?: boolean;
  delivery_offered?: boolean;
  pickup_offered?: boolean;
}): "delivery" | "pickup" {
  const deliveryOffered = group.delivery_offered !== false;
  const pickupOffered = group.pickup_offered !== false;
  if (deliveryOffered) {
    return "delivery";
  }
  if (pickupOffered) {
    return "pickup";
  }
  return deliveryOffered ? "delivery" : "pickup";
}

export function StepFulfilment({
  locale,
  session,
  accessToken,
  labels,
  countdownLabels,
  reservationExpiredMessage,
  cartPath,
  onSessionLost,
  onComplete,
  pilotMaxOrderNgwee = null,
}: StepFulfilmentProps) {
  const router = useRouter();
  const pilotCapNoticeId = useId();
  const landmarkFieldRef = useRef<HTMLDivElement>(null);
  const [landmark, setLandmark] = useState("");
  const [areaSlug, setAreaSlug] = useState<string | null>(null);
  const [addressType, setAddressType] = useState<AddressType>("home");
  // undefined = not loaded yet; null = failed (the landmark still prices delivery).
  const [areas, setAreas] = useState<DeliveryArea[] | null | undefined>(undefined);
  const [serverPromise, setServerPromise] = useState<DeliveryPromise | null>(null);
  // The API found no day to promise (shop hours): the shop confirms it.
  const [serverNeedsShop, setServerNeedsShop] = useState(false);
  const [choices, setChoices] = useState<GroupChoice[]>(
    session.vendor_groups.map((group) => ({
      vendor_id: group.vendor_id,
      fulfilment: defaultFulfilment(group),
    })),
  );
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [landmarkError, setLandmarkError] = useState<string | null>(null);
  /** Bumps on every empty-landmark Continue so focus runs even when the message is unchanged. */
  const [landmarkRevealToken, setLandmarkRevealToken] = useState(0);
  const [loading, setLoading] = useState(false);
  const [totals, setTotals] = useState<{
    subtotal_ngwee: number;
    delivery_fee_ngwee: number;
    total_ngwee: number;
    groups?: FulfilmentGroupResult[];
  } | null>(null);

  // Screen readers hear "time ran out" only once it actually has.
  const [timedOut, setTimedOut] = useState(false);
  const handleExpired = useCallback(() => {
    setTimedOut(true);
    router.push(`${cartPath}?notice=reservation_expired`);
  }, [cartPath, router]);

  useLayoutEffect(() => {
    if (!landmarkError) {
      return;
    }
    const root = landmarkFieldRef.current;
    if (!root) {
      return;
    }
    if (typeof root.scrollIntoView === "function") {
      root.scrollIntoView({ block: "center", behavior: "auto" });
    }
    root.querySelector<HTMLInputElement>("input")?.focus({ preventScroll: true });
  }, [landmarkError, landmarkRevealToken]);

  const setGroupFulfilment = (vendorId: string, fulfilment: "delivery" | "pickup") => {
    setChoices((current) =>
      current.map((choice) => (choice.vendor_id === vendorId ? { ...choice, fulfilment } : choice)),
    );
    setTotals(null);
    // The promise depends on which shops deliver, so the old server answer is stale.
    setServerPromise(null);
    setServerNeedsShop(false);
  };

  const deliveryWanted = choices.some((choice) => choice.fulfilment === "delivery");
  const areaLabels = labels.area;
  useEffect(() => {
    if (!deliveryWanted || !areaLabels || areas !== undefined) return;
    let cancelled = false;
    void (async () => {
      try {
        const client = createApiClient({ baseUrl: getApiBaseUrl() });
        const response = await client.request<{ areas: DeliveryArea[] }>("/public/config/areas");
        if (!cancelled) setAreas(Array.isArray(response.areas) ? response.areas : null);
      } catch {
        if (!cancelled) setAreas(null);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [areaLabels, areas, deliveryWanted]);

  const handleSubmit = async () => {
    setErrorMessage(null);
    const deliveryNeeded = choices.some((choice) => choice.fulfilment === "delivery");
    if (deliveryNeeded && !landmark.trim()) {
      const message = labels.guide?.landmarkRequired ?? labels.landmarkLabel;
      setLandmarkError(message);
      setLandmarkRevealToken((token) => token + 1);
      setErrorMessage(null);
      return;
    }
    setLandmarkError(null);

    setLoading(true);
    try {
      const client = createApiClient({
        baseUrl: getApiBaseUrl(),
        getToken: () => accessToken,
      });

      // Delivery orders require a persisted address_id on POST /orders.
      let addressId: string | null = null;
      if (deliveryNeeded) {
        const address = await client.request<{ id: string }>("/account/addresses", {
          method: "POST",
          body: JSON.stringify({
            landmark: landmark.trim(),
            label: labels.addressLabel,
            area_slug: areaSlug ?? undefined,
            address_type: addressType,
          }),
        });
        addressId = address.id;
      }

      const response = await client.request<{
        subtotal_ngwee: number;
        delivery_fee_ngwee: number;
        total_ngwee: number;
        groups: FulfilmentGroupResult[];
        delivery_promise?: ApiPromise | null;
        delivery_promise_needs_shop?: boolean;
      }>("/checkout/steps/fulfilment", {
        method: "POST",
        body: JSON.stringify({
          session_id: session.session_id,
          address: deliveryNeeded
            ? {
                landmark: landmark.trim(),
                area_slug: areaSlug ?? undefined,
                address_type: addressType,
              }
            : undefined,
          groups: choices,
        }),
      });
      const apiPromise = response.delivery_promise;
      setServerNeedsShop(response.delivery_promise_needs_shop === true);
      setServerPromise(
        apiPromise
          ? {
              day: apiPromise.day,
              date: apiPromise.date,
              windowStart: apiPromise.window_start,
              windowEnd: apiPromise.window_end,
            }
          : null,
      );
      const nextTotals: FulfilmentTotals = {
        subtotal_ngwee: response.subtotal_ngwee,
        delivery_fee_ngwee: response.delivery_fee_ngwee,
        total_ngwee: response.total_ngwee,
        groups: response.groups ?? [],
        addressId,
        landmark: deliveryNeeded ? landmark.trim() : null,
        deliveryOpenDays: commonOpenDays(
          choices
            .filter((choice) => choice.fulfilment === "delivery")
            .map(
              (choice) =>
                session.vendor_groups.find((g) => g.vendor_id === choice.vendor_id)?.open_days,
            ),
        ),
        addressType,
        promiseNeedsShop: response.delivery_promise_needs_shop === true,
      };
      setTotals(nextTotals);
      if (isOverPilotOrderCap(nextTotals.total_ngwee, pilotMaxOrderNgwee)) {
        return;
      }
      onComplete?.(nextTotals);
    } catch (error) {
      if (error instanceof ApiError) {
        if (error.code === "checkout.reservation_expired") {
          if (onSessionLost?.()) return;
          router.push(`${cartPath}?notice=reservation_expired`);
          return;
        }
        if (error.code === "checkout.outside_delivery_zone") {
          setErrorMessage(labels.outsideZone);
          return;
        }
      }
      setErrorMessage(labels.error);
    } finally {
      setLoading(false);
    }
  };

  const displaySubtotal = totals?.subtotal_ngwee ?? session.subtotal_ngwee;
  const displayDelivery = totals?.delivery_fee_ngwee ?? 0;
  // Until the server has priced the order, K0.00 would read as "free". Say the fee comes next.
  const deliveryFeePending =
    totals === null && choices.some((choice) => choice.fulfilment === "delivery");
  const displayTotal = totals?.total_ngwee ?? session.subtotal_ngwee;
  const overPilotCap = useMemo(
    () => isOverPilotOrderCap(displayTotal, pilotMaxOrderNgwee),
    [displayTotal, pilotMaxOrderNgwee],
  );
  const pilotCapMessage = useMemo(() => {
    const template = labels.pilotOrderLimitTemplate;
    if (!overPilotCap || pilotMaxOrderNgwee == null || !template) return null;
    return pilotOrderLimitMessage(template, pilotMaxOrderNgwee);
  }, [overPilotCap, pilotMaxOrderNgwee, labels.pilotOrderLimitTemplate]);
  const guide = labels.guide;
  const deliverySelected = choices.some((choice) => choice.fulfilment === "delivery");
  const items = session.vendor_groups.flatMap((group) => group.items);
  const hasMadeToOrder = items.some((item) => item.fulfilment_mode === "made_to_order");
  // Made-for-you items go out when ready, not the next working day: a cart with only those
  // gets no arrival sentence, and a mixed cart gets no single promised day.
  const onlyMadeToOrder =
    items.length > 0 && items.every((item) => item.fulfilment_mode === "made_to_order");
  const openDays = commonOpenDays(
    choices
      .filter((choice) => choice.fulfilment === "delivery")
      .map(
        (choice) => session.vendor_groups.find((g) => g.vendor_id === choice.vendor_id)?.open_days,
      ),
  );
  // The same-day cut-off is a Lusaka dispatch promise: only for delivery, and only
  // while the address is (or may still be) inside a Lusaka delivery zone. Pickup
  // orders and addresses the API placed outside every zone never see it.
  const outsideZone =
    errorMessage === labels.outsideZone ||
    (totals?.groups ?? []).some((group) => group.fulfilment === "delivery" && !group.delivery_zone);
  const showDispatchCutoff = Boolean(guide) && deliverySelected && !outsideZone;
  // The buyer is promised the next working day, never today. An API that still answers "today"
  // (an older release) must not put a same-day promise next to that sentence.
  const usableServerPromise = serverPromise && serverPromise.day !== "today" ? serverPromise : null;
  const promise = shopConfirmsDay(openDays)
    ? null
    : (usableServerPromise ?? deliveryPromise(new Date(), addressType, false, openDays));
  // No day can be promised (no shared open day, Sunday only, hours unreadable): the shop confirms.
  const needsShop = deliverySelected && (serverNeedsShop || promise === null);
  const promiseLine =
    deliverySelected && promise
      ? promiseCopy(promise, guide, (iso) =>
          new Intl.DateTimeFormat(`${locale}-ZM`, {
            weekday: "long",
            day: "numeric",
            month: "long",
            timeZone: "UTC",
          }).format(new Date(`${iso}T00:00:00Z`)),
        )
      : null;

  return (
    <div className="space-y-5">
      <ReservationCountdown
        expiresAt={session.expires_at}
        label={countdownLabels.label}
        expiredLabel={countdownLabels.expired}
        ariaLiveLabel={countdownLabels.ariaLive}
        onExpired={handleExpired}
      />

      <div className="space-y-1">
        <h2 {...checkoutStepHeadingProps()}>{labels.title}</h2>
        <p className="font-body text-sm text-text-2">{labels.subtitle}</p>
        <p className="font-body text-xs text-text-3">{guide?.groupHint ?? labels.mixedHint}</p>
      </div>

      {showDispatchCutoff && guide ? (
        <div
          className="space-y-1 rounded-card border border-border bg-bg-2 px-4 py-3"
          data-testid="checkout-dispatch-cutoff"
        >
          <p className="font-body text-sm font-semibold text-text">{guide.cutoffTitle}</p>
          {onlyMadeToOrder ? null : (
            <p className="font-body text-sm text-text-2">
              {needsShop ? guide.shopConfirmsDay : guide.cutoffBefore}
            </p>
          )}
          {promiseLine && !needsShop && !hasMadeToOrder ? (
            <p className="font-body text-sm font-semibold text-text" data-testid="checkout-promise">
              {promiseLine}
            </p>
          ) : null}
          {hasMadeToOrder ? (
            <p className="font-body text-xs text-text-3">{guide.cutoffMadeToOrder}</p>
          ) : null}
        </div>
      ) : null}

      {deliverySelected ? (
        <div className="space-y-3">
          {areaLabels && areas !== undefined ? (
            <AreaPicker
              areas={areas}
              value={areaSlug}
              onChange={(slug) => {
                setAreaSlug(slug);
                setTotals(null);
                setServerPromise(null);
                setServerNeedsShop(false);
              }}
              addressType={addressType}
              onAddressTypeChange={(type) => {
                setAddressType(type);
                setTotals(null);
                setServerPromise(null);
                setServerNeedsShop(false);
              }}
              labels={areaLabels}
            />
          ) : null}
          <div
            ref={landmarkFieldRef}
            className="scroll-mb-28"
            data-testid="checkout-landmark-field"
          >
            <FormField
              label={labels.landmarkLabel}
              helpText={labels.landmarkHelp}
              errorMessage={landmarkError ?? undefined}
              required
              requiredMarker="*"
            >
              <Input
                size="lg"
                value={landmark}
                placeholder={labels.landmarkPlaceholder}
                autoComplete="street-address"
                error={Boolean(landmarkError)}
                onChange={(event) => {
                  setLandmark(event.target.value);
                  setLandmarkError(null);
                  setTotals(null);
                }}
              />
            </FormField>
          </div>
          {guide ? (
            <div
              className="space-y-2 rounded-card border border-border bg-surface px-4 py-3"
              data-testid="checkout-landmark-tips"
            >
              <p className="font-body text-sm font-semibold text-text">{guide.tipsTitle}</p>
              <ul className="list-disc space-y-1 pl-5 font-body text-sm text-text-2">
                <li>{guide.tip1}</li>
                <li>{guide.tip2}</li>
                <li>{guide.tip3}</li>
              </ul>
            </div>
          ) : null}
        </div>
      ) : null}

      <div className="space-y-4">
        {session.vendor_groups.map((group) => {
          const choice = choices.find((item) => item.vendor_id === group.vendor_id);
          const fulfilment = choice?.fulfilment ?? "pickup";
          const pickup = group.pickup_location;

          return (
            <section
              key={group.vendor_id}
              className="space-y-3 rounded-card border border-border bg-surface p-4"
            >
              <div className="flex items-start justify-between gap-2">
                <h3 className="min-w-0 flex-1 font-body text-base font-semibold text-text">
                  <span className="line-clamp-2 break-words">{group.vendor_name}</span>
                </h3>
                <span className="shrink-0 font-mono text-sm text-text-2">
                  {formatK(group.subtotal_ngwee, { locale: `${locale}-ZM` })}
                </span>
              </div>

              <div className="flex flex-col gap-2">
                <div>
                  <Radio
                    name={`fulfilment-${group.vendor_id}`}
                    label={labels.delivery}
                    checked={fulfilment === "delivery"}
                    disabled={group.delivery_offered === false}
                    aria-describedby={
                      guide ? `fulfilment-help-delivery-${group.vendor_id}` : undefined
                    }
                    onChange={() => {
                      setGroupFulfilment(group.vendor_id, "delivery");
                    }}
                  />
                  {guide ? (
                    <p
                      id={`fulfilment-help-delivery-${group.vendor_id}`}
                      className="pl-8 font-body text-xs text-text-3"
                    >
                      {guide.deliveryHelp}
                    </p>
                  ) : null}
                </div>
                <div>
                  <Radio
                    name={`fulfilment-${group.vendor_id}`}
                    label={labels.pickup}
                    checked={fulfilment === "pickup"}
                    disabled={group.pickup_offered === false}
                    aria-describedby={
                      group.pickup_offered === false
                        ? `fulfilment-pickup-unavailable-${group.vendor_id}`
                        : guide
                          ? `fulfilment-help-pickup-${group.vendor_id}`
                          : undefined
                    }
                    onChange={() => {
                      setGroupFulfilment(group.vendor_id, "pickup");
                    }}
                  />
                  {group.pickup_offered === false ? (
                    <p
                      id={`fulfilment-pickup-unavailable-${group.vendor_id}`}
                      className="pl-8 font-body text-xs text-text-2"
                      data-testid="pickup-unavailable"
                    >
                      {labels.pickupUnavailable ?? labels.notOffered}
                    </p>
                  ) : guide ? (
                    <p
                      id={`fulfilment-help-pickup-${group.vendor_id}`}
                      className="pl-8 font-body text-xs text-text-3"
                    >
                      {guide.pickupHelp}
                    </p>
                  ) : null}
                </div>
              </div>

              {fulfilment === "pickup" && pickup ? (
                <div className="rounded-md bg-bg-2 px-3 py-2 text-sm text-text-2">
                  <p>{labels.pickupAt(pickup.landmark)}</p>
                  <p className="text-xs text-text-3">
                    {labels.pickupHours(
                      formatPickupHours(pickup.hours, locale, labels.pickupClosed),
                    )}
                  </p>
                </div>
              ) : null}

              {group.delivery_offered === false || group.pickup_offered === false ? (
                <p className="font-body text-xs text-text-2" data-testid="fulfilment-not-offered">
                  {labels.notOffered}
                </p>
              ) : null}
            </section>
          );
        })}
      </div>

      <div className="space-y-2 rounded-card border border-border bg-bg-2 px-4 py-3 font-mono text-sm">
        <div className="flex justify-between">
          <span>{labels.subtotal}</span>
          <span>{formatK(displaySubtotal, { locale: `${locale}-ZM` })}</span>
        </div>
        <div className="flex justify-between">
          <span>{labels.deliveryFees}</span>
          <span data-testid="delivery-fees-value">
            {deliveryFeePending
              ? labels.deliveryFeesPending
              : formatK(displayDelivery, { locale: `${locale}-ZM` })}
          </span>
        </div>
        <div className="flex justify-between font-semibold text-text">
          <span>{labels.total}</span>
          <span>{formatK(displayTotal, { locale: `${locale}-ZM` })}</span>
        </div>
      </div>

      <CheckoutStickyActions>
        {errorMessage ? (
          <p role="alert" className="font-body text-sm text-danger">
            {errorMessage}
          </p>
        ) : null}

        {pilotCapMessage ? (
          <PilotOrderCapNotice id={pilotCapNoticeId} message={pilotCapMessage} />
        ) : null}

        <Button
          type="button"
          size="lg"
          className="w-full min-h-11"
          loading={loading}
          loadingLabel={labels.loading}
          disabled={loading || overPilotCap}
          aria-describedby={pilotCapMessage ? pilotCapNoticeId : undefined}
          data-testid="checkout-fulfilment-continue"
          onClick={() => {
            void handleSubmit();
          }}
        >
          {labels.continue}
        </Button>
      </CheckoutStickyActions>

      <p className="sr-only" aria-live="assertive">
        {timedOut ? reservationExpiredMessage : ""}
      </p>
    </div>
  );
}
