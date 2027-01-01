"use client";

import { ApiError, apiErrorSentence, createApiClient, type ApiErrorMessages } from "@vergeo/config";
import { detectZambiaNetwork } from "@vergeo/config/zambia-network";
import { formatK } from "@vergeo/i18n";
import { Button } from "@vergeo/ui/src/button";
import { FormField } from "@vergeo/ui/src/form-field";
import { Input } from "@vergeo/ui/src/input";
import { Radio } from "@vergeo/ui/src/radio";
import Link from "next/link";
import { useEffect, useId, useMemo, useRef, useState, type ReactNode } from "react";

import {
  DEFAULT_COUNTRY_CODE,
  formatE164,
  isValidZambianMobile,
  normalizeNationalNumber,
} from "../../../(auth)/_components/auth-utils";
import { getApiBaseUrl } from "../../../../../lib/api-base-url";
import { checkoutStepHeadingProps } from "../../../../../lib/focus-checkout-step";
import { isOverPilotOrderCap, pilotOrderLimitMessage } from "../../../../../lib/pilot-order-cap";
import { PilotOrderCapNotice } from "../../_components/pilot-order-cap-notice";

import { CheckoutStickyActions } from "./checkout-sticky-actions";
import { PaymentRailChoice } from "./payment-rail-choice";

export type PaymentMethod = "momo" | "card" | "cod";
export type MomoRail = "mtn" | "airtel";

export type PaymentStepLabels = {
  title: string;
  subtitle: string;
  momo: string;
  card: string;
  cod: string;
  momoHelp: string;
  cardHelp: string;
  codHelp: string;
  railMtn: string;
  railAirtel: string;
  payerLabel: string;
  payerHelp: string;
  payerPlaceholder: string;
  countryCode: string;
  nationalNumber: string;
  cardExplainer: string;
  /** Full escrow + Lenco explainer (payment step only). */
  escrowExplainer: string;
  /** Lenco collection fee is customer-borne: the provider adds it on approval. */
  providerFeeNote?: string;
  codIneligible: (cap: string) => string;
  codUnavailableTitle: string;
  /** Shown instead of the over-cap text when COD needs a verified phone (pilot). */
  codNeedsVerifiedPhone?: string;
  /** The cash on delivery switch is off. */
  codSwitchedOff?: string;
  codNotForTickets?: string;
  /** Coupon and gift checkouts are paid online only. */
  codNotForThisOrder?: string;
  selected: string;
  unavailable: string;
  continue: string;
  loading: string;
  required: string;
  invalidPayer: string;
  railRequired: string;
  /** Number prefix belongs to another network than the one chosen. */
  railMismatch?: string;
  /** Zamtel numbers cannot pay at checkout yet. */
  railZamtel?: string;
  codRejected: string;
  /** Pilot: one open cash on delivery order per account. */
  codOpenOrderLimit?: string;
  railRejected: string;
  error: string;
  /** Shown when the API payment kill-switch blocks momo/card initiation. */
  paymentsDisabled: string;
  /** Plain-language sentences for API error codes (shared map); used before the generic `error`. */
  apiErrors?: ApiErrorMessages;
  /** UX pass 4 — plain-language COD explainer. Templates use {amount} / {cap} / {total}. */
  codGuide?: PaymentCodGuideLabels;
  /** ICU template `checkout.payment.pilotOrderLimit` ({limit}). */
  pilotOrderLimitTemplate?: string;
  /** `checkout.payment.pilotDailyLimit` ({limit}, {remaining}), shown on a refused order. */
  pilotDailyLimitTemplate?: string;
  /** `checkout.payment.pilotPlatformLimit`, shown on a refused order. */
  pilotPlatformLimit?: string;
};

export type PaymentCodGuideLabels = {
  title: string;
  step1: string;
  step2: string;
  step3: string;
  capNote: string;
  overCap: string;
  editCart: string;
};

function fill(template: string, values: Record<string, string>): string {
  return Object.entries(values).reduce(
    (result, [key, value]) => result.split(`{${key}}`).join(value),
    template,
  );
}

export type CodUnavailableReason =
  | "switched_off"
  | "tickets"
  | "not_for_this_order"
  | "over_limit"
  | "phone_not_confirmed"
  | "open_cash_order";

/** Why cash isn't offered, in words. `null` means the order is over the cash limit. */
function codUnavailableText(options: PaymentOptions, labels: PaymentStepLabels): string | null {
  const texts: Record<CodUnavailableReason, string | null | undefined> = {
    switched_off: labels.codSwitchedOff,
    tickets: labels.codNotForTickets,
    not_for_this_order: labels.codNotForThisOrder,
    over_limit: null,
    phone_not_confirmed: labels.codNeedsVerifiedPhone,
    open_cash_order: labels.codOpenOrderLimit,
  };
  // An older API sends no reason, only the phone flag.
  const reason =
    options.cod_unavailable_reason ??
    (options.cod_requires_verified_phone ? "phone_not_confirmed" : "over_limit");
  return texts[reason] ?? null;
}

export type PaymentOptions = {
  session_id: string;
  subtotal_ngwee: number;
  delivery_fee_ngwee: number;
  total_ngwee: number;
  cod_cap_ngwee: number;
  cod_eligible: boolean;
  /** COD would be offered but the account has no verified phone (pilot unverified contact). */
  cod_requires_verified_phone?: boolean;
  /** Set when `cod_eligible` is false. Absent on an older API. */
  cod_unavailable_reason?: CodUnavailableReason | null;
  /** Coupon discount already taken off total_ngwee (items only). */
  discount_ngwee?: number;
  coupon_code?: string | null;
  /**
   * Methods the API will accept right now: momo/card only while the payment
   * kill switch is on, cod only when the total is within the cap. Absent on an
   * older API, in which case every method is shown as before.
   */
  available_methods?: PaymentMethod[];
};

export type ValidatedPayment = {
  method: PaymentMethod;
  rail: MomoRail | null;
  payer_number: string | null;
};

/**
 * Pre-resolved options for a server-created checkout group (paid ticket / service
 * deposit). The amount comes from `GET /checkout/groups/{id}`; the cart-session
 * option fetch and `/checkout/steps/payment` validation are skipped, COD is never
 * offered, and `onComplete` starts the payment (errors surface in this step).
 */
export type PresetPayment = {
  options: PaymentOptions;
  methods: ReadonlyArray<"momo" | "card">;
  continueLabel?: string;
};

type StepPaymentProps = {
  locale: string;
  sessionId: string;
  accessToken: string;
  labels: PaymentStepLabels;
  onComplete: (payment: ValidatedPayment, options: PaymentOptions) => void | Promise<void>;
  preset?: PresetPayment;
  pilotMaxOrderNgwee?: number | null;
};

function MethodOption({ selected, children }: { selected: boolean; children: ReactNode }) {
  return (
    <div
      className={[
        "rounded-card border p-4 transition-[border-color,background-color] duration-fast ease-std motion-reduce:transition-none",
        selected
          ? "border-primary bg-primary/5"
          : "border-border bg-surface hover:border-primary/50",
      ].join(" ")}
      data-selected={selected ? "true" : "false"}
    >
      {children}
    </div>
  );
}

/**
 * The buyer's last explicit choice survives a checkout restart (reload, sign-in
 * remount, a fresh checkout session). Without it every restart fell back to
 * Mobile Money, so a cash pick could silently become an online payment.
 */
export const PAYMENT_METHOD_STORAGE_KEY = "vergeo5:checkout-payment-method:v1";

export function readStoredPaymentMethod(): PaymentMethod | null {
  try {
    const value = window.sessionStorage.getItem(PAYMENT_METHOD_STORAGE_KEY);
    return value === "momo" || value === "card" || value === "cod" ? value : null;
  } catch {
    return null;
  }
}

function storePaymentMethod(method: PaymentMethod) {
  try {
    window.sessionStorage.setItem(PAYMENT_METHOD_STORAGE_KEY, method);
  } catch {
    // Storage blocked: the choice just does not survive a restart.
  }
}

export function StepPayment({
  locale,
  sessionId,
  accessToken,
  labels,
  onComplete,
  preset,
  pilotMaxOrderNgwee = null,
}: StepPaymentProps) {
  const errorRef = useRef<HTMLParagraphElement | null>(null);
  const groupLabelId = useId();
  const pilotCapNoticeId = useId();
  const [options, setOptions] = useState<PaymentOptions | null>(preset?.options ?? null);
  const [method, setMethodState] = useState<PaymentMethod>(() =>
    preset
      ? !preset.methods.includes("momo")
        ? "card"
        : "momo"
      : (readStoredPaymentMethod() ?? "momo"),
  );
  const setMethod = (next: PaymentMethod) => {
    setMethodState(next);
    // The pay-later (preset) flow must not overwrite the single-checkout choice.
    if (!preset) storePaymentMethod(next);
  };
  const [rail, setRail] = useState<MomoRail>("mtn");
  const [nationalNumber, setNationalNumber] = useState("");
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [initializing, setInitializing] = useState(!preset);
  // Never offer a method the API has said it will refuse: with online payments
  // switched off a buyer must not be walked through a MoMo or card form first.
  const offered: ReadonlyArray<PaymentMethod> | null = preset
    ? (preset.methods as ReadonlyArray<PaymentMethod>)
    : (options?.available_methods ?? null);
  const offers = (candidate: PaymentMethod) => (offered ? offered.includes(candidate) : true);
  const nothingOffered = offered !== null && offered.length === 0;
  const detectedNetwork = method === "momo" ? detectZambiaNetwork(nationalNumber) : null;
  const zamtelBlocked = detectedNetwork === "zamtel";
  const railMismatch =
    detectedNetwork !== null && detectedNetwork !== "zamtel" && detectedNetwork !== rail;
  const networkProblem = zamtelBlocked
    ? (labels.railZamtel ?? labels.railRejected)
    : railMismatch
      ? (labels.railMismatch ?? labels.railRejected)
      : null;

  const overPilotCap = useMemo(
    () => (options ? isOverPilotOrderCap(options.total_ngwee, pilotMaxOrderNgwee) : false),
    [options, pilotMaxOrderNgwee],
  );
  const pilotCapMessage = useMemo(() => {
    const template = labels.pilotOrderLimitTemplate;
    if (!overPilotCap || pilotMaxOrderNgwee == null || !template) return null;
    return pilotOrderLimitMessage(template, pilotMaxOrderNgwee);
  }, [overPilotCap, pilotMaxOrderNgwee, labels.pilotOrderLimitTemplate]);

  useEffect(() => {
    if (preset) {
      return;
    }
    let cancelled = false;
    const loadOptions = async () => {
      setInitializing(true);
      try {
        const client = createApiClient({
          baseUrl: getApiBaseUrl(),
          getToken: () => accessToken,
        });
        const response = await client.request<PaymentOptions>(
          `/checkout/steps/payment-options?session_id=${encodeURIComponent(sessionId)}`,
        );
        if (!cancelled) {
          setOptions(response);
          const available = response.available_methods;
          if (available) {
            const first = available[0];
            if (first && !available.includes(method)) {
              setMethodState(first);
            }
          } else if (!response.cod_eligible && method === "cod") {
            setMethodState("momo");
          }
        }
      } catch {
        if (!cancelled) {
          setErrorMessage(labels.error);
        }
      } finally {
        if (!cancelled) {
          setInitializing(false);
        }
      }
    };
    void loadOptions();
    return () => {
      cancelled = true;
    };
  }, [accessToken, labels.error, method, preset, sessionId]);

  useEffect(() => {
    if (!errorMessage) {
      return;
    }
    const node = errorRef.current;
    if (node && typeof node.scrollIntoView === "function") {
      node.scrollIntoView({ block: "nearest", behavior: "smooth" });
    }
  }, [errorMessage]);

  const handleSubmit = async () => {
    setErrorMessage(null);

    if (method === "momo") {
      if (!nationalNumber.trim()) {
        setErrorMessage(labels.required);
        return;
      }
      if (!isValidZambianMobile(nationalNumber)) {
        setErrorMessage(labels.invalidPayer);
        return;
      }
      if (networkProblem) {
        setErrorMessage(networkProblem);
        return;
      }
    }

    setLoading(true);
    if (preset) {
      try {
        await onComplete(
          {
            method,
            rail: method === "momo" ? rail : null,
            payer_number:
              method === "momo" ? formatE164(DEFAULT_COUNTRY_CODE, nationalNumber) : null,
          },
          preset.options,
        );
        // Success navigates away; keep the button busy so it cannot double-submit.
      } catch (error) {
        setErrorMessage(
          error instanceof ApiError && error.code === "payments_disabled"
            ? labels.paymentsDisabled
            : error instanceof ApiError && error.code === "checkout.invalid_payer_number"
              ? labels.invalidPayer
              : (apiErrorSentence(error, labels.apiErrors ?? {}) ?? labels.error),
        );
        setLoading(false);
      }
      return;
    }
    try {
      const client = createApiClient({
        baseUrl: getApiBaseUrl(),
        getToken: () => accessToken,
      });
      const payerNumber =
        method === "momo" ? formatE164(DEFAULT_COUNTRY_CODE, nationalNumber) : undefined;
      const response = await client.request<PaymentOptions & ValidatedPayment>(
        "/checkout/steps/payment",
        {
          method: "POST",
          body: JSON.stringify({
            session_id: sessionId,
            method,
            rail: method === "momo" ? rail : undefined,
            payer_number: payerNumber,
          }),
        },
      );
      onComplete(
        {
          method: response.method,
          rail: response.rail,
          payer_number: response.payer_number,
        },
        {
          session_id: response.session_id,
          subtotal_ngwee: response.subtotal_ngwee,
          delivery_fee_ngwee: response.delivery_fee_ngwee,
          total_ngwee: response.total_ngwee,
          cod_cap_ngwee: response.cod_cap_ngwee,
          cod_eligible: response.cod_eligible,
        },
      );
    } catch (error) {
      if (error instanceof ApiError) {
        if (error.code === "checkout.cod_ineligible") {
          setErrorMessage(labels.codRejected);
          return;
        }
        if (error.code === "checkout.cod_open_order_limit") {
          setErrorMessage(labels.codOpenOrderLimit ?? labels.codRejected);
          return;
        }
        if (error.code === "checkout.rail_not_allowed") {
          setErrorMessage(labels.railRejected);
          return;
        }
        if (error.code === "checkout.invalid_payer_number") {
          setErrorMessage(labels.invalidPayer);
          return;
        }
        if (error.code === "checkout.rail_number_mismatch") {
          setErrorMessage(labels.railMismatch ?? labels.railRejected);
          return;
        }
        if (error.code === "checkout.rail_required") {
          setErrorMessage(labels.railRequired);
          return;
        }
        if (error.code === "payments_disabled") {
          setErrorMessage(labels.paymentsDisabled);
          return;
        }
      }
      setErrorMessage(apiErrorSentence(error, labels.apiErrors ?? {}) ?? labels.error);
    } finally {
      setLoading(false);
    }
  };

  if (initializing || !options) {
    return (
      <p className="font-body text-sm text-text-3" aria-live="polite">
        {labels.loading}
      </p>
    );
  }

  const codCapFormatted = formatK(options.cod_cap_ngwee, {
    locale: `${locale}-ZM`,
  });
  const totalFormatted = formatK(options.total_ngwee, {
    locale: `${locale}-ZM`,
  });
  const codGuide = labels.codGuide;
  const codBlockedText = codUnavailableText(options, labels);

  return (
    <div className="space-y-5">
      <div className="space-y-1">
        <h2 id={groupLabelId} {...checkoutStepHeadingProps()}>
          {labels.title}
        </h2>
        <p className="font-body text-sm text-text-2">{labels.subtitle}</p>
      </div>

      <div
        role="radiogroup"
        aria-labelledby={groupLabelId}
        className="flex flex-col gap-3"
        data-testid="checkout-payment-methods"
      >
        {offers("momo") ? (
          <MethodOption selected={method === "momo"}>
            <div className="flex items-start justify-between gap-3">
              <Radio
                name="payment-method"
                label={labels.momo}
                checked={method === "momo"}
                onChange={() => {
                  setMethod("momo");
                  setErrorMessage(null);
                }}
              />
              {method === "momo" ? (
                <span className="shrink-0 rounded-full bg-primary px-2 py-0.5 text-xs font-medium text-surface">
                  {labels.selected}
                </span>
              ) : null}
            </div>
            <p className="mt-2 pl-8 font-body text-sm text-text-2">{labels.momoHelp}</p>
          </MethodOption>
        ) : null}

        {offers("card") ? (
          <MethodOption selected={method === "card"}>
            <div className="flex items-start justify-between gap-3">
              <Radio
                name="payment-method"
                label={labels.card}
                checked={method === "card"}
                onChange={() => {
                  setMethod("card");
                  setErrorMessage(null);
                }}
              />
              {method === "card" ? (
                <span className="shrink-0 rounded-full bg-primary px-2 py-0.5 text-xs font-medium text-surface">
                  {labels.selected}
                </span>
              ) : null}
            </div>
            <p className="mt-2 pl-8 font-body text-sm text-text-2">{labels.cardHelp}</p>
          </MethodOption>
        ) : null}

        {preset ? null : options.cod_eligible ? (
          <MethodOption selected={method === "cod"}>
            <div className="flex items-start justify-between gap-3">
              <Radio
                name="payment-method"
                label={labels.cod}
                checked={method === "cod"}
                onChange={() => {
                  setMethod("cod");
                  setErrorMessage(null);
                }}
              />
              {method === "cod" ? (
                <span className="shrink-0 rounded-full bg-primary px-2 py-0.5 text-xs font-medium text-surface">
                  {labels.selected}
                </span>
              ) : null}
            </div>
            <p className="mt-2 pl-8 font-body text-sm text-text-2">{labels.codHelp}</p>
            {codGuide && method === "cod" ? (
              <div
                className="mt-3 space-y-2 rounded-md bg-bg-2 px-3 py-3"
                data-testid="checkout-cod-guide"
              >
                <p className="font-body text-sm font-semibold text-text">{codGuide.title}</p>
                <ul className="list-disc space-y-1 pl-5 font-body text-sm text-text-2">
                  <li>{codGuide.step1}</li>
                  <li>{fill(codGuide.step2, { amount: totalFormatted })}</li>
                  <li>{codGuide.step3}</li>
                </ul>
                <p className="font-body text-xs text-text-3">
                  {fill(codGuide.capNote, { cap: codCapFormatted })}
                </p>
              </div>
            ) : null}
          </MethodOption>
        ) : (
          <div
            className="rounded-card border border-dashed border-border bg-bg-2 p-4"
            data-testid="checkout-cod-unavailable"
          >
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <p className="font-body text-sm font-semibold text-text-3">{labels.cod}</p>
                <p className="mt-1 font-body text-sm font-medium text-text">
                  {labels.codUnavailableTitle}
                </p>
                {codBlockedText ? (
                  <p
                    className="mt-1 font-body text-sm text-text-2"
                    data-testid={
                      options.cod_requires_verified_phone
                        ? "checkout-cod-needs-verified-phone"
                        : "checkout-cod-unavailable-reason"
                    }
                  >
                    {codBlockedText}
                  </p>
                ) : (
                  <p className="mt-1 font-body text-sm text-text-2">
                    {labels.codIneligible(codCapFormatted)}
                  </p>
                )}
                {codGuide && !codBlockedText ? (
                  <>
                    <p className="mt-2 font-body text-sm text-text-2">
                      {fill(codGuide.overCap, {
                        total: totalFormatted,
                        cap: codCapFormatted,
                      })}
                    </p>
                    <Link
                      href={`/${locale}/cart`}
                      className="mt-1 inline-flex min-h-11 items-center font-body text-sm font-medium text-primary underline-offset-2 hover:underline focus-visible:outline-none focus-visible:shadow-focusRing"
                    >
                      {codGuide.editCart}
                    </Link>
                  </>
                ) : null}
              </div>
              <span className="shrink-0 rounded-full bg-surface px-2 py-0.5 text-xs font-medium text-text-3">
                {labels.unavailable}
              </span>
            </div>
          </div>
        )}
      </div>

      {method !== "cod" && labels.escrowExplainer.trim() ? (
        <p
          className="font-body text-sm text-text-2"
          data-testid="checkout-payment-escrow-explainer"
        >
          {labels.escrowExplainer}
        </p>
      ) : null}

      {method === "momo" && offers("momo") ? (
        <div className="space-y-4 rounded-card border border-border bg-surface p-4">
          <div className="flex flex-col gap-2" role="radiogroup" aria-label={labels.momo}>
            <PaymentRailChoice
              name="momo-rail"
              rail="mtn"
              label={labels.railMtn}
              checked={rail === "mtn"}
              onChange={() => {
                setRail("mtn");
              }}
            />
            <PaymentRailChoice
              name="momo-rail"
              rail="airtel"
              label={labels.railAirtel}
              checked={rail === "airtel"}
              onChange={() => {
                setRail("airtel");
              }}
            />
          </div>
          <FormField
            label={labels.payerLabel}
            helpText={labels.payerHelp}
            errorMessage={networkProblem ?? errorMessage ?? undefined}
            required
            requiredMarker="*"
            asGroup
          >
            {/* Input carries `w-full` from field styles, which beats `w-24` in the
                generated CSS — size the prefix via a wrapper so the row fits 360px. */}
            <div className="flex min-w-0 gap-2">
              <div className="w-24 shrink-0">
                <Input
                  size="lg"
                  className="text-center font-mono"
                  value={DEFAULT_COUNTRY_CODE}
                  readOnly
                  aria-label={labels.countryCode}
                />
              </div>
              <Input
                size="lg"
                className="min-w-0 flex-1 font-mono"
                type="tel"
                inputMode="numeric"
                autoComplete="tel-national"
                placeholder={labels.payerPlaceholder}
                aria-label={labels.nationalNumber}
                aria-required
                value={nationalNumber}
                error={Boolean(errorMessage ?? networkProblem)}
                onChange={(event) => {
                  const next = normalizeNationalNumber(event.target.value);
                  setNationalNumber(next);
                  // The number decides the network: pick it for the buyer so a
                  // prompt is never pushed to the wrong operator.
                  const network = detectZambiaNetwork(next);
                  if (network === "mtn" || network === "airtel") {
                    setRail(network);
                  }
                  setErrorMessage(null);
                }}
              />
            </div>
          </FormField>
        </div>
      ) : null}

      {method === "card" && offers("card") ? (
        <div className="rounded-card border border-border bg-bg-2 px-4 py-3">
          <p className="font-body text-sm text-text-2">{labels.cardExplainer}</p>
        </div>
      ) : null}

      {labels.providerFeeNote &&
      ((method === "momo" && offers("momo")) || (method === "card" && offers("card"))) ? (
        <p className="font-body text-xs text-text-2" data-testid="checkout-provider-fee-note">
          {labels.providerFeeNote}
        </p>
      ) : null}

      {errorMessage && method !== "momo" ? (
        <p
          ref={errorRef}
          role="alert"
          className="font-body text-sm text-danger"
          data-testid="checkout-payment-error"
        >
          {errorMessage}
        </p>
      ) : null}

      {errorMessage && method === "momo" ? (
        <span ref={errorRef} className="sr-only" aria-hidden="true" />
      ) : null}

      <CheckoutStickyActions>
        {pilotCapMessage ? (
          <PilotOrderCapNotice id={pilotCapNoticeId} message={pilotCapMessage} />
        ) : null}

        {nothingOffered ? (
          <p
            role="alert"
            className="font-body text-sm text-danger"
            data-testid="checkout-payments-off"
          >
            {labels.paymentsDisabled}
          </p>
        ) : (
          <Button
            type="button"
            size="lg"
            className="w-full min-h-11"
            loading={loading}
            loadingLabel={labels.loading}
            disabled={loading || overPilotCap || (method === "momo" && networkProblem !== null)}
            aria-describedby={pilotCapMessage ? pilotCapNoticeId : undefined}
            data-testid="checkout-payment-continue"
            onClick={() => {
              void handleSubmit();
            }}
          >
            {preset?.continueLabel ?? labels.continue}
          </Button>
        )}
      </CheckoutStickyActions>
    </div>
  );
}
