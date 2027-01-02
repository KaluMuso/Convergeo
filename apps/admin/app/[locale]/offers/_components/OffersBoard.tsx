"use client";

import { formatLusakaDateTimeWithYear } from "@vergeo/i18n";
import { Button } from "@vergeo/ui/src/button";
import { Modal } from "@vergeo/ui/src/modal";
import { SearchField } from "@vergeo/ui/src/search-field";
import { Select } from "@vergeo/ui/src/select";
import { notify } from "@vergeo/ui/src/toast";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";

import { AdminStatusPill } from "../../_components/admin-status-pill";
import { AdminLoadFailure } from "../../_components/AdminLoadFailure";
import { resolveQueueLoadFailure } from "../../_components/queue-load-failure";
import { EmptyBlock, LoadingBlock } from "../../_components/StateBlocks";
import {
  buildAdminPauseBody,
  isOpenServiceBookingsConflict,
  resolveAdminOffersError,
} from "../_lib/offer-pause";

import {
  type AdminOffer,
  type AdminOfferFilters,
  DEFAULT_FILTERS,
  listOffers,
  OFFER_STATES,
  OFFER_STATUSES,
  OFFER_TYPES,
  setOfferPaused,
} from "./api";

type OffersBoardProps = {
  locale: string;
};

type PendingAction = {
  offer: AdminOffer;
  pause: boolean;
};

const NOTE_MAX = 500;

function openServiceBookingCount(offer: AdminOffer): number {
  return Math.max(0, offer.open_service_bookings ?? 0);
}

function formatWhen(value: string | null, locale: string): string | null {
  if (!value) {
    return null;
  }
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? null : formatLusakaDateTimeWithYear(date, locale);
}

export function OffersBoard({ locale }: OffersBoardProps) {
  const t = useTranslations("admin.offers");
  const tStates = useTranslations("admin.boards.states.offers");
  const [filters, setFilters] = useState<AdminOfferFilters>(DEFAULT_FILTERS);
  const [search, setSearch] = useState("");
  const [items, setItems] = useState<AdminOffer[]>([]);
  const [truncated, setTruncated] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [permissionDenied, setPermissionDenied] = useState(false);
  const [pending, setPending] = useState<PendingAction | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    setPermissionDenied(false);
    try {
      const data = await listOffers(filters);
      setItems(data.items);
      setTruncated(data.truncated);
    } catch (err) {
      const failure = resolveQueueLoadFailure(err);
      setPermissionDenied(failure.permissionDenied);
      setError(t(failure.messageKey));
    } finally {
      setLoading(false);
    }
  }, [filters, t]);

  useEffect(() => {
    void load();
  }, [load]);

  const onActionDone = (updated: AdminOffer) => {
    setPending(null);
    setItems((current) => current.map((item) => (item.id === updated.id ? updated : item)));
    notify.success(updated.paused_by_admin ? t("pausedToast") : t("unpausedToast"));
  };

  return (
    <div className="space-y-4">
      <form
        className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-4"
        role="search"
        aria-label={t("filters.label")}
        onSubmit={(event) => {
          event.preventDefault();
          setFilters((current) => ({ ...current, q: search }));
        }}
      >
        <label className="block text-sm text-text">
          <span className="mb-1 block font-medium">{t("filters.state")}</span>
          <Select
            value={filters.state}
            onChange={(event) =>
              setFilters((current) => ({
                ...current,
                state: event.target.value as AdminOfferFilters["state"],
              }))
            }
          >
            <option value="all">{t("filters.all")}</option>
            {OFFER_STATES.map((value) => (
              <option key={value} value={value}>
                {t(`state.${value}`)}
              </option>
            ))}
          </Select>
        </label>
        <label className="block text-sm text-text">
          <span className="mb-1 block font-medium">{t("filters.status")}</span>
          <Select
            value={filters.status}
            onChange={(event) =>
              setFilters((current) => ({
                ...current,
                status: event.target.value as AdminOfferFilters["status"],
              }))
            }
          >
            <option value="all">{t("filters.all")}</option>
            {OFFER_STATUSES.map((value) => (
              <option key={value} value={value}>
                {t(`status.${value}`)}
              </option>
            ))}
          </Select>
        </label>
        <label className="block text-sm text-text">
          <span className="mb-1 block font-medium">{t("filters.type")}</span>
          <Select
            value={filters.offerType}
            onChange={(event) =>
              setFilters((current) => ({
                ...current,
                offerType: event.target.value as AdminOfferFilters["offerType"],
              }))
            }
          >
            <option value="all">{t("filters.all")}</option>
            {OFFER_TYPES.map((value) => (
              <option key={value} value={value}>
                {t(`type.${value}`)}
              </option>
            ))}
          </Select>
        </label>
        <label className="block text-sm text-text sm:col-span-2 lg:col-span-1">
          <span className="mb-1 block font-medium">{t("filters.search")}</span>
          <span className="flex min-w-0 gap-2">
            <SearchField
              className="min-h-11 min-w-0 flex-1"
              value={search}
              maxLength={120}
              placeholder={t("filters.searchPlaceholder")}
              onChange={(event) => setSearch(event.target.value)}
              aria-label={t("filters.search")}
            />
            <Button
              type="submit"
              variant="secondary"
              className="shrink-0"
              loadingLabel={t("loading")}
            >
              {t("filters.apply")}
            </Button>
          </span>
        </label>
      </form>

      {loading ? <LoadingBlock label={t("loading")} rows={4} /> : null}

      {!loading && error ? (
        <AdminLoadFailure
          permissionDenied={permissionDenied}
          message={error}
          hint={permissionDenied ? t("permissionDeniedHint") : undefined}
          retryLabel={t("retry")}
          onRetry={() => void load()}
        />
      ) : null}

      {!loading && !error && items.length === 0 ? (
        <EmptyBlock
          title={tStates("emptyTitle")}
          body={tStates("emptyBody")}
          illustration="no-results"
        />
      ) : null}

      {!loading && !error && items.length > 0 ? (
        <ul className="space-y-3" aria-label={t("listLabel")}>
          {items.map((offer) => {
            const starts = formatWhen(offer.starts_at, locale);
            const ends = formatWhen(offer.ends_at, locale);
            const openBookings = openServiceBookingCount(offer);
            return (
              <li
                key={offer.id}
                className="rounded-lg border border-border bg-surface p-4 shadow-sm"
                data-testid="admin-offer"
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="min-w-0 space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <AdminStatusPill label={t(`type.${offer.offer_type}`)} tone="info" />
                      <AdminStatusPill label={t(`status.${offer.status}`)} tone="neutral" />
                      {offer.paused_by_admin ? (
                        <AdminStatusPill label={t("state.admin_paused")} tone="danger" />
                      ) : offer.live ? (
                        <AdminStatusPill label={t("state.live")} tone="success" />
                      ) : null}
                    </div>
                    <h2 className="break-words font-medium text-text">{offer.title}</h2>
                    <p className="text-sm text-muted">
                      {t("vendor", { name: offer.vendor_name ?? offer.vendor_id })}
                    </p>
                    <p className="text-xs text-muted">
                      {ends
                        ? t("window", { starts: starts ?? "", ends })
                        : t("windowOpen", { starts: starts ?? "" })}
                    </p>
                    <p className="text-xs text-muted">
                      {offer.per_customer_limit
                        ? t("perCustomer", { count: offer.per_customer_limit })
                        : t("perCustomerUnlimited")}
                      {offer.gift_stock_total !== null
                        ? ` · ${t("giftStock", {
                            reserved: offer.gift_stock_reserved,
                            total: offer.gift_stock_total,
                          })}`
                        : ""}
                    </p>
                    {offer.admin_note ? (
                      <p className="break-words text-xs text-text">
                        {t("note", { note: offer.admin_note })}
                      </p>
                    ) : null}
                    {offer.offer_type === "bundle" && openBookings > 0 ? (
                      <p
                        className="text-sm text-warning"
                        role="status"
                        data-testid="open-service-bookings"
                      >
                        {t("openServiceBookings", { count: openBookings })}
                      </p>
                    ) : null}
                  </div>
                  <button
                    type="button"
                    className={`inline-flex min-h-11 items-center rounded-md border px-3 text-sm ${
                      offer.paused_by_admin
                        ? "border-primary text-primary"
                        : "border-danger text-danger"
                    }`}
                    onClick={() => setPending({ offer, pause: !offer.paused_by_admin })}
                  >
                    {offer.paused_by_admin ? t("actions.unpause") : t("actions.pause")}
                  </button>
                </div>
              </li>
            );
          })}
        </ul>
      ) : null}

      {truncated ? <p className="text-xs text-muted">{t("truncated")}</p> : null}

      {pending ? (
        <PauseDialog
          offer={pending.offer}
          pause={pending.pause}
          onClose={() => setPending(null)}
          onDone={onActionDone}
        />
      ) : null}
    </div>
  );
}

type PauseDialogProps = {
  offer: AdminOffer;
  pause: boolean;
  onClose: () => void;
  onDone: (offer: AdminOffer) => void;
};

export function PauseDialog({ offer, pause, onClose, onDone }: PauseDialogProps) {
  const t = useTranslations("admin.offers");
  const [note, setNote] = useState(pause ? "" : (offer.admin_note ?? ""));
  const [force, setForce] = useState(false);
  const [reason, setReason] = useState("");
  const [showForcePath, setShowForcePath] = useState(
    pause && offer.offer_type === "bundle" && openServiceBookingCount(offer) > 0,
  );
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async () => {
    setSubmitting(true);
    setError(null);
    const built = buildAdminPauseBody(pause, note, force, reason);
    if (!built.ok) {
      setError(t(built.messageKey));
      setSubmitting(false);
      return;
    }
    try {
      onDone(await setOfferPaused(offer.id, pause, built.body));
    } catch (caught) {
      if (pause && isOpenServiceBookingsConflict(caught)) {
        setShowForcePath(true);
      }
      setError(resolveAdminOffersError(t, t.has.bind(t), caught, "actions.failure"));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Modal
      open
      onClose={submitting ? () => undefined : onClose}
      title={pause ? t("actions.pauseTitle") : t("actions.unpauseTitle")}
      closeOnEscape={!submitting}
      closeOnScrimClick={!submitting}
      panelStyle={{ width: "min(100% - 2rem, 28rem)" }}
      data-testid="offer-pause-dialog"
    >
      <div className="space-y-2">
        <p className="break-words text-sm text-muted">
          {pause
            ? t("actions.pauseBody", { title: offer.title })
            : t("actions.unpauseBody", { title: offer.title })}
        </p>
        <label className="mt-4 block text-sm text-text">
          {t("actions.noteLabel")}
          <textarea
            className="mt-1 w-full rounded-md border border-border px-3 py-2 text-sm"
            rows={3}
            maxLength={NOTE_MAX}
            value={note}
            onChange={(event) => setNote(event.target.value)}
            placeholder={t("actions.notePlaceholder")}
          />
        </label>
        <p className="mt-1 text-xs text-muted">{t("actions.audited")}</p>
        {pause && showForcePath ? (
          <div className="mt-3 space-y-2 rounded-md border border-warning/40 bg-warning/5 p-3">
            <p className="text-sm text-text">{t("errors.openServiceBookings")}</p>
            <label className="flex min-h-11 items-start gap-2 text-sm text-text">
              <input
                type="checkbox"
                className="mt-1"
                checked={force}
                onChange={(event) => setForce(event.target.checked)}
                data-testid="offer-force-pause"
              />
              <span>{t("actions.forcePauseLabel")}</span>
            </label>
            {force ? (
              <label className="block text-sm text-text">
                {t("actions.forcePauseReasonLabel")}
                <textarea
                  className="mt-1 w-full rounded-md border border-border px-3 py-2 text-sm"
                  rows={2}
                  maxLength={NOTE_MAX}
                  value={reason}
                  onChange={(event) => setReason(event.target.value)}
                  placeholder={t("actions.forcePauseReasonPlaceholder")}
                  data-testid="offer-force-reason"
                />
              </label>
            ) : null}
          </div>
        ) : null}
        {error ? (
          <p className="mt-2 text-sm text-danger" role="alert">
            {error}
          </p>
        ) : null}
        <div className="mt-4 flex flex-wrap justify-end gap-2">
          <button
            type="button"
            className="inline-flex min-h-11 items-center rounded-md border border-border px-4 text-sm"
            onClick={onClose}
            disabled={submitting}
          >
            {t("actions.cancel")}
          </button>
          <button
            type="button"
            data-testid="offer-pause-confirm"
            className={`inline-flex min-h-11 items-center rounded-md px-4 text-sm font-medium ${
              pause ? "bg-danger text-on-danger" : "bg-primary text-[var(--primary-btn-fg)]"
            }`}
            onClick={() => void submit()}
            disabled={submitting || (pause && force && !reason.trim())}
          >
            {submitting
              ? t("actions.submitting")
              : pause
                ? t("actions.confirmPause")
                : t("actions.confirmUnpause")}
          </button>
        </div>
      </div>
    </Modal>
  );
}
