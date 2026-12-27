"use client";

import { createApiClient } from "@vergeo/config";
import { Button } from "@vergeo/ui/src/button";
import { useCallback, useEffect, useState } from "react";

import { getApiBaseUrl } from "../../../../../../lib/api-base-url";
import { useSession } from "../../../../../../lib/customer-session";

import type { BuyerDeliveryPin } from "../../_components/orders-api";

export type DeliveryPinLabels = {
  title: string;
  body: string;
  someoneElse: string;
  keepSafe: string;
  show: string;
  loading: string;
  hide: string;
  gone: string;
  /** Too many wrong tries: the PIN no longer works and Convergeo settles the delivery. */
  needsReview: string;
  error: string;
  /** Contains `{pin}`, filled in here. */
  pinAria: string;
};

type DeliveryPinBlockProps = {
  orderId: string;
  labels: DeliveryPinLabels;
  /** The server says the PIN no longer works. */
  needsReview?: boolean;
};

type PinView =
  | { kind: "hidden" }
  | { kind: "loading" }
  | { kind: "shown"; pin: string }
  | { kind: "gone" }
  | { kind: "needsReview" }
  | { kind: "error" };

/**
 * The buyer's delivery PIN, for orders the shop delivers itself (#1811).
 *
 * The PIN is fetched only when the buyer taps, with the live session. It is never part of the
 * server-rendered page, so a page kept by the browser cannot show it to the next person.
 */
export function DeliveryPinBlock({
  orderId,
  labels,
  needsReview: pinIsDead = false,
}: DeliveryPinBlockProps) {
  const { session, loading: sessionLoading } = useSession();
  const [ownView, setView] = useState<PinView>({ kind: "hidden" });
  // The page refreshes itself while open: once the server says the PIN is dead, that wins.
  const view: PinView = pinIsDead ? { kind: "needsReview" } : ownView;
  const token = session?.access_token ?? null;

  const showPin = useCallback(async () => {
    setView({ kind: "loading" });
    try {
      const client = createApiClient({ baseUrl: getApiBaseUrl(), getToken: () => token });
      const { pin, needs_review: needsReview } = await client.request<BuyerDeliveryPin>(
        `/account/orders/${encodeURIComponent(orderId)}/delivery-pin`,
        { cache: "no-store" },
      );
      setView(pin ? { kind: "shown", pin } : { kind: needsReview ? "needsReview" : "gone" });
    } catch {
      setView({ kind: "error" });
    }
  }, [orderId, token]);

  // Leaving the page hides the PIN again, so the browser's Back button cannot bring it up.
  useEffect(() => {
    const hide = () =>
      setView((current) => (current.kind === "needsReview" ? current : { kind: "hidden" }));
    window.addEventListener("pagehide", hide);
    return () => window.removeEventListener("pagehide", hide);
  }, []);

  return (
    <section
      aria-labelledby="delivery-pin-heading"
      className="space-y-3 rounded border border-border bg-surface p-4"
      data-testid="delivery-pin"
    >
      <h3 id="delivery-pin-heading" className="font-display text-h3 text-display-ink">
        {labels.title}
      </h3>
      {/* Once the PIN is dead, nothing here may still tell the buyer to give it. */}
      {view.kind === "needsReview" ? null : <p className="text-sm text-text-2">{labels.body}</p>}

      <div aria-live="polite">
        {view.kind === "shown" && token ? (
          <p
            aria-label={labels.pinAria.replace("{pin}", view.pin.split("").join(" "))}
            role="img"
            className="rounded bg-bg-2 p-3 text-center font-mono text-2xl tracking-widest text-display-ink"
            data-testid="delivery-pin-value"
          >
            {view.pin}
          </p>
        ) : view.kind === "gone" ? (
          <p className="text-sm text-display-ink">{labels.gone}</p>
        ) : view.kind === "needsReview" ? (
          <p className="text-sm text-display-ink">{labels.needsReview}</p>
        ) : view.kind === "error" ? (
          <p className="text-sm text-error">{labels.error}</p>
        ) : null}
      </div>

      {view.kind === "gone" || view.kind === "needsReview" ? null : view.kind === "shown" ? (
        <Button
          type="button"
          variant="secondary"
          className="min-h-11 w-full"
          loadingLabel={labels.loading}
          onClick={() => setView({ kind: "hidden" })}
        >
          {labels.hide}
        </Button>
      ) : (
        <Button
          type="button"
          className="min-h-11 w-full"
          loading={view.kind === "loading"}
          loadingLabel={labels.loading}
          disabled={sessionLoading || view.kind === "loading"}
          onClick={() => void showPin()}
        >
          {labels.show}
        </Button>
      )}

      {view.kind === "needsReview" ? null : (
        <p className="text-sm text-text-2">{labels.someoneElse}</p>
      )}
      <p className="text-xs text-text-2">{labels.keepSafe}</p>
    </section>
  );
}
