"use client";

import { formatK } from "@vergeo/i18n";
import { Button } from "@vergeo/ui/src/button";
import { PriceBlock } from "@vergeo/ui/src/price-block";
import Link from "next/link";
import { useLocale, useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useState } from "react";

import { getApiBaseUrl } from "../../../../../../lib/api-base-url";
import { attendeeNamesComplete, cleanedAttendeeNames, resizeNames } from "../_lib/attendee-names";
import { isPastEventInstance } from "../_lib/instance-time";
import { buyerPlatformFeeNgwee, parsePlatformFeeBps } from "../_lib/platform-fee";
import { isEarlyBirdActive, nextTierUpsell, resolveUnitPriceNgwee } from "../_lib/resolve-price";
import { splitTicketPerks, tierSpotsRemaining } from "../_lib/tier-availability";

import { ticketPurchaseErrorKey } from "./ticket-purchase-error";

export type TicketPickerInstance = {
  id: string;
  starts_at: string;
  ends_at?: string | null;
  capacity: number;
  spots_sold: number;
  spots_remaining: number;
  is_sold_out: boolean;
};

export type TicketPickerType = {
  id: string;
  kind: "fixed" | "tier" | "free_rsvp";
  name: string;
  price_ngwee: number;
  qty_cap: number | null;
  tickets_sold: number;
  is_sold_out: boolean;
  is_free: boolean;
  attendee_named: boolean;
  early_bird_price_ngwee: number | null;
  early_bird_until: string | null;
  tiers: { min_qty: number; price_ngwee: number }[];
  perks?: string | null;
};

export type TicketPickerProps = {
  eventSlug: string;
  /** Short-lived proof, issued only after an access-code unlock. Never a code. */
  eventAccessProof?: string | null;
  instances: TicketPickerInstance[];
  ticketTypes: TicketPickerType[];
  isSoldOut: boolean;
  /** False while only free tickets are open; the API refuses paid ones too. */
  paidTicketsLive: boolean;
  platformFeePayer?: "organiser" | "buyer";
  /** Buyer fee rate (bps) from the events API; without it a buyer-pays total is not shown. */
  platformFeeBps?: number | null;
};

async function getAccessToken(): Promise<string | null> {
  const { createBrowserClient } = await import("@vergeo/auth");
  const supabase = createBrowserClient();
  const { data } = await supabase.auth.getSession();
  return data.session?.access_token ?? null;
}

function formatInstanceDate(iso: string, locale: string): string {
  return new Intl.DateTimeFormat(locale, {
    weekday: "short",
    day: "numeric",
    month: "short",
    hour: "numeric",
    minute: "2-digit",
    timeZone: "Africa/Lusaka",
  }).format(new Date(iso));
}

function formatEarlyBirdUntil(iso: string, locale: string): string {
  return new Intl.DateTimeFormat(locale, {
    day: "numeric",
    month: "short",
    timeZone: "Africa/Lusaka",
  }).format(new Date(iso));
}

function maxQtyForType(ticket: TicketPickerType, instance: TicketPickerInstance | null): number {
  if (!instance || ticket.is_sold_out || instance.is_sold_out) {
    return 0;
  }
  const caps: number[] = [20];
  if (ticket.qty_cap !== null) {
    caps.push(Math.max(0, ticket.qty_cap - ticket.tickets_sold));
  }
  caps.push(Math.max(0, instance.spots_remaining));
  return Math.min(...caps.filter((value) => value >= 0));
}

export function TicketPicker({
  eventSlug,
  eventAccessProof,
  instances,
  ticketTypes,
  isSoldOut,
  paidTicketsLive,
  platformFeePayer = "organiser",
  platformFeeBps = null,
}: TicketPickerProps) {
  const t = useTranslations("events.ticketPurchase");
  const tEvents = useTranslations("events");
  const locale = useLocale();
  const [selectedInstanceId, setSelectedInstanceId] = useState(
    () => instances.find((instance) => !isPastEventInstance(instance))?.id ?? "",
  );
  const isOpen = (ticket: TicketPickerType) => ticket.is_free || paidTicketsLive;
  const [selectedTypeId, setSelectedTypeId] = useState(
    () =>
      (
        ticketTypes.find((ticket) => isOpen(ticket) && !ticket.is_sold_out) ??
        ticketTypes.find(isOpen) ??
        ticketTypes[0]
      )?.id ?? "",
  );
  const [qty, setQty] = useState(1);
  const [attendeeNames, setAttendeeNames] = useState<string[]>([]);
  const [promoCode, setPromoCode] = useState("");
  const [loading, setLoading] = useState(false);
  const [adding, setAdding] = useState(false);
  const [addedToCart, setAddedToCart] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [goingHref, setGoingHref] = useState<string | null>(null);
  const [isAuthed, setIsAuthed] = useState<boolean | null>(null);

  const upcomingInstances = useMemo(
    () => instances.filter((instance) => !isPastEventInstance(instance)),
    [instances],
  );

  const selectedInstance = useMemo(
    () => upcomingInstances.find((instance) => instance.id === selectedInstanceId) ?? null,
    [upcomingInstances, selectedInstanceId],
  );

  const selectedType = useMemo(
    () => ticketTypes.find((ticket) => ticket.id === selectedTypeId) ?? null,
    [ticketTypes, selectedTypeId],
  );

  const maxQty = useMemo(() => {
    if (!selectedType) {
      return 0;
    }
    return maxQtyForType(selectedType, selectedInstance);
  }, [selectedType, selectedInstance]);

  // Resolved unit price mirrors the server's resolve_unit_price so the shown total
  // matches what the buyer will actually pay once early-bird / group discounts apply.
  const resolvedUnitNgwee = useMemo(() => {
    if (!selectedType || selectedType.is_free) {
      return 0;
    }
    return resolveUnitPriceNgwee(selectedType, qty, new Date());
  }, [selectedType, qty]);

  const lineTotalNgwee = resolvedUnitNgwee * qty;
  const feeBps = parsePlatformFeeBps(platformFeeBps);
  const buyerPaysFee = platformFeePayer === "buyer" && !selectedType?.is_free;
  // Buyer pays the fee but the API gave no rate: never show a total that omits it.
  const feeUnknown = buyerPaysFee && feeBps === null;
  const platformFeeNgwee =
    buyerPaysFee && feeBps !== null ? buyerPlatformFeeNgwee(lineTotalNgwee, feeBps) : 0;
  const checkoutTotalNgwee = lineTotalNgwee + platformFeeNgwee;

  const earlyBirdActive = useMemo(
    () => (selectedType ? isEarlyBirdActive(selectedType, new Date()) : false),
    [selectedType],
  );

  const hasDiscounts = Boolean(
    selectedType && !selectedType.is_free && (earlyBirdActive || selectedType.tiers.length > 0),
  );

  const namesRequired = Boolean(selectedType?.attendee_named);

  // Keep the name inputs in step with quantity while a named type is selected.
  useEffect(() => {
    if (!namesRequired) {
      return;
    }
    setAttendeeNames((prev) => resizeNames(prev, qty));
  }, [namesRequired, qty]);

  const namesComplete = !namesRequired || attendeeNamesComplete(attendeeNames, qty);

  // Contextual nudge: the nearest higher group tier that would lower the price at
  // the current quantity ("add N more to pay K… each"). Null when nothing improves.
  const upsell = useMemo(
    () =>
      selectedType && !selectedType.is_free ? nextTierUpsell(selectedType, qty, new Date()) : null,
    [selectedType, qty],
  );

  const selectedOpen = selectedType !== null && isOpen(selectedType);
  const somePaidClosed = ticketTypes.some((ticket) => !isOpen(ticket));

  const canSubmit =
    !isSoldOut &&
    selectedOpen &&
    selectedInstance !== null &&
    selectedType !== null &&
    maxQty > 0 &&
    qty >= 1 &&
    qty <= maxQty &&
    namesComplete &&
    !loading;

  const checkAuth = useCallback(async () => {
    const token = await getAccessToken();
    setIsAuthed(Boolean(token));
    return token;
  }, []);

  useEffect(() => {
    void checkAuth();
  }, [checkAuth]);

  const handleSubmit = useCallback(async () => {
    setError(null);
    setMessage(null);
    if (!selectedInstance || !selectedType) {
      return;
    }

    const token = await checkAuth();
    if (!token) {
      setError(t("loginRequired"));
      return;
    }

    if (selectedType.attendee_named && !attendeeNamesComplete(attendeeNames, qty)) {
      setError(t("errors.attendeeNamesRequired"));
      return;
    }

    setLoading(true);
    const path = selectedType.is_free ? "/tickets/rsvp" : "/tickets/checkout";
    try {
      const response = await fetch(`${getApiBaseUrl().replace(/\/$/, "")}${path}`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        credentials: "include",
        body: JSON.stringify({
          instance_id: selectedInstance.id,
          ticket_type_id: selectedType.id,
          qty,
          ...(eventAccessProof ? { event_access_proof: eventAccessProof } : {}),
          ...(selectedType.attendee_named
            ? { attendee_names: cleanedAttendeeNames(attendeeNames, qty) }
            : {}),
          ...(!selectedType.is_free && promoCode.trim()
            ? { promo_code: promoCode.trim().toUpperCase() }
            : {}),
        }),
      });

      const payload: unknown = await response.json();
      if (!response.ok) {
        const apiError =
          payload &&
          typeof payload === "object" &&
          "error" in payload &&
          typeof (payload as { error?: { code?: string; message?: string } }).error?.code ===
            "string"
            ? (payload as { error: { code: string; message: string } }).error
            : null;
        setError(t(`errors.${ticketPurchaseErrorKey(apiError?.code)}`));
        return;
      }

      const redirectTo =
        payload &&
        typeof payload === "object" &&
        "redirect_to" in payload &&
        typeof (payload as { redirect_to?: string }).redirect_to === "string"
          ? (payload as { redirect_to: string }).redirect_to
          : null;

      if (selectedType.is_free) {
        // RSVP is idempotent server-side; show "You're going" instead of a redirect.
        setGoingHref(redirectTo ? `/${locale}${redirectTo}` : null);
        setMessage(t("successRsvp"));
        return;
      }
      setMessage(t("successCheckout"));
      if (redirectTo) {
        window.location.assign(`/${locale}${redirectTo}`);
      }
    } catch {
      setError(t("errors.generic"));
    } finally {
      setLoading(false);
    }
  }, [
    attendeeNames,
    checkAuth,
    eventAccessProof,
    locale,
    promoCode,
    qty,
    selectedInstance,
    selectedType,
    t,
  ]);

  // Unified cart: put the tickets in the cart next to products and pay once.
  // The cart module is loaded on demand so the event page bundle stays lean.
  const handleAddToCart = useCallback(async () => {
    setError(null);
    setMessage(null);
    setAddedToCart(false);
    if (!selectedInstance || !selectedType || selectedType.is_free) {
      return;
    }
    const token = await checkAuth();
    if (!token) {
      setError(t("loginRequired"));
      return;
    }
    if (selectedType.attendee_named && !attendeeNamesComplete(attendeeNames, qty)) {
      setError(t("errors.attendeeNamesRequired"));
      return;
    }
    setAdding(true);
    try {
      const cart = await import("../../../_components/cart/mini-cart-drawer");
      await cart.putCartTicketLine({
        instanceId: selectedInstance.id,
        ticketTypeId: selectedType.id,
        qty,
        ...(selectedType.attendee_named
          ? { attendeeNames: cleanedAttendeeNames(attendeeNames, qty) }
          : {}),
        ...(eventAccessProof ? { eventAccessProof } : {}),
      });
      setAddedToCart(true);
      setMessage(t("addedToCart"));
    } catch (caught) {
      const code =
        caught && typeof caught === "object" && "code" in caught
          ? String((caught as { code: unknown }).code)
          : null;
      setError(t(`errors.${ticketPurchaseErrorKey(code)}`));
    } finally {
      setAdding(false);
    }
  }, [attendeeNames, checkAuth, eventAccessProof, qty, selectedInstance, selectedType, t]);

  if (ticketTypes.length === 0) {
    return null;
  }

  return (
    <section
      id="event-ticket-picker"
      className="flex flex-col gap-4 rounded-lg border border-border bg-surface p-5 shadow-2"
      aria-labelledby={`ticket-picker-${eventSlug}`}
    >
      <h2 id={`ticket-picker-${eventSlug}`} className="font-display text-h3 text-display-ink">
        {tEvents("detail.tickets")}
      </h2>

      {upcomingInstances.length > 0 ? (
        <label className="flex flex-col gap-1.5 text-sm">
          <span className="font-medium text-text-2">{t("selectInstance")}</span>
          <select
            className="min-h-11 rounded-md border border-border bg-bg px-3 text-text"
            value={selectedInstanceId}
            onChange={(event) => {
              setSelectedInstanceId(event.target.value);
              setQty(1);
            }}
          >
            {upcomingInstances.map((instance) => (
              <option key={instance.id} value={instance.id} disabled={instance.is_sold_out}>
                {formatInstanceDate(instance.starts_at, locale)}
                {instance.is_sold_out ? ` — ${t("soldOut")}` : ""}
              </option>
            ))}
          </select>
        </label>
      ) : null}

      <label className="flex flex-col gap-1.5 text-sm">
        <span className="font-medium text-text-2">{t("selectType")}</span>
        <select
          className="min-h-11 rounded-md border border-border bg-bg px-3 text-text"
          value={selectedTypeId}
          onChange={(event) => {
            setSelectedTypeId(event.target.value);
            setQty(1);
            setAttendeeNames([]);
          }}
        >
          {ticketTypes.map((ticket) => (
            <option
              key={ticket.id}
              value={ticket.id}
              disabled={ticket.is_sold_out || !isOpen(ticket)}
            >
              {ticket.name}
              {ticket.is_free ? "" : ` — ${formatK(ticket.price_ngwee)}`}
              {isOpen(ticket)
                ? ticket.is_sold_out
                  ? ` (${t("soldOut")})`
                  : ""
                : ` (${t("comingSoonOption")})`}
            </option>
          ))}
        </select>
      </label>

      {somePaidClosed ? (
        <p
          className="rounded-md bg-bg-2 px-3 py-2 text-sm text-text-2"
          data-testid="paid-tickets-coming-soon"
        >
          {t("paidComingSoon")}
        </p>
      ) : null}

      {selectedType &&
      tierSpotsRemaining(selectedType.qty_cap, selectedType.tickets_sold) !== null ? (
        <p className="text-xs font-medium text-warning" data-testid="tier-left">
          {t("remaining", {
            count: tierSpotsRemaining(selectedType.qty_cap, selectedType.tickets_sold)!,
          })}
        </p>
      ) : null}

      {selectedType && splitTicketPerks(selectedType.perks).length > 0 ? (
        <ul className="list-disc space-y-0.5 pl-5 text-xs text-text-2">
          {splitTicketPerks(selectedType.perks).map((perk) => (
            <li key={perk}>{perk}</li>
          ))}
        </ul>
      ) : null}

      {hasDiscounts && selectedOpen ? (
        <div className="flex flex-col gap-1 rounded-md bg-bg-2 px-3 py-2 text-xs">
          {earlyBirdActive &&
          selectedType.early_bird_price_ngwee !== null &&
          selectedType.early_bird_until !== null ? (
            <>
              <p className="font-medium text-success">
                {t("earlyBird", {
                  price: formatK(selectedType.early_bird_price_ngwee),
                  until: formatEarlyBirdUntil(selectedType.early_bird_until, locale),
                })}
              </p>
              <p className="text-text-3">
                {t("earlyBirdEnds", {
                  until: formatEarlyBirdUntil(selectedType.early_bird_until, locale),
                })}
              </p>
            </>
          ) : null}
          {selectedType.tiers.length > 0 ? (
            <ul className="flex flex-col gap-0.5 text-text-2">
              {selectedType.tiers.map((tier) => (
                <li key={tier.min_qty}>
                  {t("groupTier", {
                    minQty: tier.min_qty,
                    price: formatK(tier.price_ngwee),
                  })}
                </li>
              ))}
            </ul>
          ) : null}
        </div>
      ) : null}

      {selectedOpen ? (
        <div className="flex items-center justify-between gap-3">
          <span className="text-sm font-medium text-text-2">{t("quantity")}</span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              className="flex min-h-11 min-w-11 items-center justify-center rounded-md border border-border text-lg font-semibold text-text transition-colors hover:border-primary hover:text-primary focus-visible:outline-none focus-visible:shadow-focusRing disabled:cursor-not-allowed disabled:opacity-50 disabled:hover:border-border disabled:hover:text-text"
              aria-label={t("decrease")}
              disabled={qty <= 1 || maxQty === 0}
              onClick={() => setQty((value) => Math.max(1, value - 1))}
            >
              {t("decreaseSymbol")}
            </button>
            <span className="min-w-8 text-center font-mono text-sm font-semibold">{qty}</span>
            <button
              type="button"
              className="flex min-h-11 min-w-11 items-center justify-center rounded-md border border-border text-lg font-semibold text-text transition-colors hover:border-primary hover:text-primary focus-visible:outline-none focus-visible:shadow-focusRing disabled:cursor-not-allowed disabled:opacity-50 disabled:hover:border-border disabled:hover:text-text"
              aria-label={t("increase")}
              disabled={qty >= maxQty || maxQty === 0}
              onClick={() => setQty((value) => Math.min(maxQty, value + 1))}
            >
              {t("increaseSymbol")}
            </button>
          </div>
        </div>
      ) : null}

      {namesRequired && selectedOpen ? (
        <fieldset className="flex flex-col gap-2 border-0 p-0">
          <legend className="text-sm font-medium text-text-2">{t("attendeeNamesLabel")}</legend>
          {attendeeNames.map((name, index) => (
            <input
              key={index}
              type="text"
              className="min-h-11 rounded-md border border-border bg-bg px-3 text-sm text-text"
              value={name}
              onChange={(event) => {
                const next = event.target.value;
                setAttendeeNames((prev) => {
                  const copy = resizeNames(prev, qty);
                  copy[index] = next;
                  return copy;
                });
              }}
              placeholder={t("attendeeNamePlaceholder")}
              aria-label={t("attendeeNameLabel", { index: index + 1 })}
              autoComplete="off"
            />
          ))}
        </fieldset>
      ) : null}

      {selectedOpen && upsell && upsell.min_qty <= maxQty ? (
        <button
          type="button"
          className="text-left text-xs font-medium text-primary"
          onClick={() => setQty(upsell.min_qty)}
        >
          {t("groupUpsell", {
            count: upsell.min_qty - qty,
            price: formatK(upsell.price_ngwee),
          })}
        </button>
      ) : null}

      {selectedOpen && !selectedType.is_free ? (
        <label className="flex flex-col gap-1.5 text-sm">
          <span className="font-medium text-text-2">{t("promoCode")}</span>
          <input
            type="text"
            autoCapitalize="characters"
            autoComplete="off"
            className="min-h-11 rounded-md border border-border bg-bg px-3 text-sm text-text"
            value={promoCode}
            onChange={(event) => setPromoCode(event.target.value)}
            placeholder={t("promoCodePlaceholder")}
          />
        </label>
      ) : null}

      {selectedOpen && !selectedType.is_free && !feeUnknown ? (
        <div className="flex flex-col gap-1 text-sm">
          {platformFeeNgwee > 0 ? (
            <>
              <div className="flex items-center justify-between text-text-2">
                <span>{t("subtotal")}</span>
                <PriceBlock ngwee={lineTotalNgwee} />
              </div>
              <div className="flex items-center justify-between text-text-2">
                <span>{t("platformFee")}</span>
                <PriceBlock ngwee={platformFeeNgwee} />
              </div>
            </>
          ) : null}
          <div className="flex items-center justify-between">
            <span className="text-text-2">{t("total")}</span>
            <PriceBlock ngwee={checkoutTotalNgwee} />
          </div>
        </div>
      ) : null}

      {selectedOpen && !selectedType.is_free && resolvedUnitNgwee < selectedType.price_ngwee ? (
        <p className="text-right text-xs text-success">
          {t("discountApplied", { price: formatK(resolvedUnitNgwee) })}
        </p>
      ) : null}

      {selectedOpen && isAuthed === false ? (
        <p className="text-sm text-text-2">
          <Link
            href={`/${locale}/login?next=${encodeURIComponent(`/${locale}/e/${eventSlug}`)}`}
            className="font-semibold text-primary"
          >
            {t("loginRequired")}
          </Link>
        </p>
      ) : null}

      {goingHref !== null || (selectedType?.is_free && message) ? (
        <p
          className="w-full rounded-md bg-success/10 py-3 text-center font-semibold text-success"
          role="status"
        >
          {t("going")}
          {goingHref ? (
            <>
              {" · "}
              <a className="underline" href={goingHref}>
                {t("viewTicket")}
              </a>
            </>
          ) : null}
        </p>
      ) : selectedOpen ? (
        <Button
          type="button"
          variant="primary"
          className="w-full"
          disabled={!canSubmit}
          loading={loading}
          loadingLabel={t("processing")}
          onClick={() => {
            void handleSubmit();
          }}
        >
          {selectedType.is_free ? t("freeRsvpCta") : t("payCta")}
        </Button>
      ) : null}

      {selectedOpen && !selectedType.is_free ? (
        <Button
          type="button"
          variant="secondary"
          className="w-full"
          disabled={!canSubmit || adding}
          loading={adding}
          loadingLabel={t("addingToCart")}
          data-testid="ticket-add-to-cart"
          onClick={() => {
            void handleAddToCart();
          }}
        >
          {t("addToCart")}
        </Button>
      ) : null}

      {addedToCart ? (
        <p className="text-center text-sm">
          <Link href={`/${locale}/cart`} className="font-semibold text-primary">
            {t("viewCart")}
          </Link>
        </p>
      ) : null}

      {message ? <p className="text-center text-sm text-success">{message}</p> : null}
      {error ? <p className="text-center text-sm text-danger">{error}</p> : null}
    </section>
  );
}
