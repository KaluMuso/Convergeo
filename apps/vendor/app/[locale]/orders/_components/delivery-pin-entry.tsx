"use client";

import { useSession } from "@vergeo/auth/use-session";
import { ApiError, createApiClient } from "@vergeo/config";
import { useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";

import { getApiBaseUrl } from "../../../../lib/api-base-url";
import { Button, FormField, Input } from "../../listings/new/_lib/ui";

/** From the API: nothing to enter, the shop must enter the PIN, or Convergeo settles it. */
export type DeliveryPinState = "none" | "open" | "review";

const PIN_LENGTH = 4;

type DeliveryPinEntryProps = {
  orderId: string;
  state: Exclude<DeliveryPinState, "none">;
  onDelivered: () => void;
  /** The order moved on without us (e.g. an earlier try did arrive): load it again. */
  onStale: () => void;
};

function numberDetail(error: ApiError, key: string): number | null {
  const details = error.details as Record<string, unknown> | null | undefined;
  const value = details?.[key];
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

/** A shop that delivers its own order enters the buyer's PIN to mark it delivered (#1811). */
export function DeliveryPinEntry({ orderId, state, onDelivered, onStale }: DeliveryPinEntryProps) {
  const t = useTranslations("vendor");
  const { session } = useSession();
  const [pin, setPin] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | undefined>();
  const [inReview, setInReview] = useState(state === "review");

  const messageFor = (caught: unknown): string => {
    if (caught instanceof ApiError) {
      if (caught.code === "delivery_pin_invalid") {
        return t("orders.deliveryPin.wrong", {
          count: numberDetail(caught, "attempts_remaining") ?? 1,
        });
      }
      if (caught.status === 429) {
        const seconds = numberDetail(caught, "retry_after") ?? 60;
        return t("orders.deliveryPin.locked", { minutes: Math.max(1, Math.ceil(seconds / 60)) });
      }
      if (caught.status === 409) {
        return t("orders.errors.invalidTransition");
      }
      if (caught.status === 403 || caught.status === 404) {
        return t("orders.errors.forbidden");
      }
    }
    return t("orders.errors.actionFailed");
  };

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (submitting) {
      return;
    }
    if (pin.length !== PIN_LENGTH) {
      setError(t("orders.deliveryPin.incomplete"));
      return;
    }
    setSubmitting(true);
    setError(undefined);
    try {
      const client = createApiClient({
        baseUrl: getApiBaseUrl(),
        getToken: () => session?.access_token ?? null,
      });
      await client.request(`/vendor/orders/${orderId}/delivered`, {
        method: "POST",
        body: JSON.stringify({ pin }),
      });
      setPin("");
      onDelivered();
    } catch (caught) {
      if (caught instanceof ApiError && caught.code === "delivery_pin_admin_review") {
        setInReview(true);
        return;
      }
      if (caught instanceof ApiError && caught.code === "delivery_pin_invalid") {
        setPin("");
      }
      setError(messageFor(caught));
      if (caught instanceof ApiError && caught.status === 409) {
        onStale();
      }
    } finally {
      setSubmitting(false);
    }
  };

  if (inReview) {
    return (
      <section
        className="flex flex-col gap-2 rounded-xl border border-border bg-surface p-4"
        aria-labelledby="delivery-pin-review-heading"
        role="status"
        data-testid="vendor-delivery-pin-review"
      >
        <h2 id="delivery-pin-review-heading" className="text-base font-semibold text-text">
          {t("orders.deliveryPin.reviewTitle")}
        </h2>
        <p className="text-sm text-text-2">{t("orders.deliveryPin.reviewBody")}</p>
      </section>
    );
  }

  return (
    <section
      className="flex flex-col gap-3 rounded-xl border border-primary bg-primary-tint p-4"
      aria-labelledby="delivery-pin-heading"
      data-testid="vendor-delivery-pin"
    >
      <h2 id="delivery-pin-heading" className="text-base font-semibold text-text">
        {t("orders.deliveryPin.title")}
      </h2>
      <p className="text-sm text-text-2">{t("orders.deliveryPin.body")}</p>
      <form className="flex flex-col gap-3" onSubmit={(event) => void handleSubmit(event)}>
        <FormField
          label={t("orders.deliveryPin.label")}
          id="delivery-pin-input"
          errorMessage={error}
        >
          <Input
            value={pin}
            onChange={(event) => setPin(event.target.value.replace(/\D/g, "").slice(0, PIN_LENGTH))}
            inputMode="numeric"
            autoComplete="off"
            maxLength={PIN_LENGTH}
            disabled={submitting}
            data-testid="vendor-delivery-pin-input"
          />
        </FormField>
        <Button
          type="submit"
          className="min-h-12 w-full text-base"
          loading={submitting}
          loadingLabel={t("orders.deliveryPin.submitting")}
          data-testid="vendor-delivery-pin-submit"
        >
          {t("orders.deliveryPin.submit")}
        </Button>
      </form>
      <p className="text-xs text-text-2">{t("orders.deliveryPin.help")}</p>
    </section>
  );
}
