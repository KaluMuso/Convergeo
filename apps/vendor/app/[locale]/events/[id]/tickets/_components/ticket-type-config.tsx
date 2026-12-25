"use client";

import { useSession } from "@vergeo/auth/use-session";
import { formatK } from "@vergeo/i18n";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useState } from "react";

import { VendorErrorState } from "../../../../_components/async-state";
import { Button, FormField, Input, Select, Spinner } from "../../../../listings/new/_lib/ui";
import { EventApprovalNote } from "../../../_components/event-approval-note";
import { eventErrorText } from "../../../_lib/event-errors";
import { createEventsClient, type EventReadResponse } from "../../../_lib/events-client";
import {
  isValidFreePrice,
  isValidPaidPrice,
  ngweeToZmwInput,
  zmwDecimalToNgwee,
} from "../_lib/money";
import {
  createTicketsClient,
  type TicketKind,
  type TicketTypeSummary,
} from "../_lib/tickets-client";

import { AllocationEditor } from "./allocation-editor";
import { PricingEditor } from "./pricing-editor";

type TicketTypeConfigProps = {
  locale: string;
  eventId: string;
};

type TypeDraft = {
  kind: TicketKind;
  name: string;
  priceZmw: string;
  qtyCap: string;
  perCustomerCap: string;
  attendeeNamed: boolean;
  perks: string;
};

const EMPTY_DRAFT: TypeDraft = {
  kind: "fixed",
  name: "",
  priceZmw: "",
  qtyCap: "",
  perCustomerCap: "",
  attendeeNamed: false,
  perks: "",
};

function draftFromType(type: TicketTypeSummary): TypeDraft {
  return {
    kind: type.kind,
    name: type.name,
    priceZmw: type.kind === "free_rsvp" ? "0.00" : ngweeToZmwInput(type.price_ngwee),
    qtyCap: type.qty_cap === null ? "" : String(type.qty_cap),
    perCustomerCap: type.per_customer_cap === null ? "" : String(type.per_customer_cap),
    attendeeNamed: type.attendee_named,
    perks: type.perks ?? "",
  };
}

/** Blank means no limit; anything that isn't a whole number above zero is a mistake. */
function parseLimit(value: string): number | null | "invalid" {
  const trimmed = value.trim();
  if (!trimmed) {
    return null;
  }
  return /^[1-9]\d{0,8}$/.test(trimmed) ? Number(trimmed) : "invalid";
}

export function TicketTypeConfig({ locale, eventId }: TicketTypeConfigProps) {
  const t = useTranslations("vendor");
  const tCommon = useTranslations("common");
  const { session, loading: sessionLoading } = useSession();
  const [types, setTypes] = useState<TicketTypeSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [showForm, setShowForm] = useState(false);
  const [draft, setDraft] = useState<TypeDraft>(EMPTY_DRAFT);
  const [allocationTypeId, setAllocationTypeId] = useState<string | null>(null);
  const [pricingTypeId, setPricingTypeId] = useState<string | null>(null);
  const [standing, setStanding] = useState<EventReadResponse | null>(null);

  const signedIn = Boolean(session);
  const getToken = useCallback(() => session?.access_token ?? null, [session?.access_token]);
  const ticketsClient = useMemo(() => createTicketsClient(getToken), [getToken]);

  const eventsClient = useMemo(() => createEventsClient(getToken), [getToken]);

  // Only for the notes at the top; the ticket types work without it.
  const loadStanding = useCallback(async () => {
    try {
      setStanding(await eventsClient.getEvent(eventId));
    } catch {
      setStanding(null);
    }
  }, [eventId, eventsClient]);

  const loadTypes = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [rows] = await Promise.all([ticketsClient.listTicketTypes(eventId), loadStanding()]);
      setTypes(rows);
    } catch {
      setTypes([]);
      setError(t("tickets.errors.loadFailed"));
    } finally {
      setLoading(false);
    }
  }, [eventId, loadStanding, t, ticketsClient]);

  useEffect(() => {
    if (sessionLoading) {
      return;
    }
    if (!signedIn) {
      setLoading(false);
      return;
    }
    void loadTypes();
  }, [loadTypes, signedIn, sessionLoading]);

  const resetForm = () => {
    setDraft(EMPTY_DRAFT);
    setEditingId(null);
    setShowForm(false);
  };

  const startCreate = () => {
    setDraft(EMPTY_DRAFT);
    setEditingId(null);
    setShowForm(true);
    setNotice(null);
    setError(null);
  };

  const startEdit = (type: TicketTypeSummary) => {
    setDraft(draftFromType(type));
    setEditingId(type.id);
    setShowForm(true);
    setNotice(null);
    setError(null);
  };

  const handleKindChange = (kind: TicketKind) => {
    setDraft((current) => ({
      ...current,
      kind,
      priceZmw: kind === "free_rsvp" ? "0.00" : current.priceZmw,
    }));
  };

  const validateDraft = (): string | null => {
    if (!draft.name.trim()) {
      return t("tickets.errors.required");
    }
    if (draft.kind === "free_rsvp") {
      if (!isValidFreePrice(draft.priceZmw)) {
        return t("tickets.errors.freeMustBeZero");
      }
    } else if (!isValidPaidPrice(draft.priceZmw)) {
      return t("tickets.errors.priceInvalid");
    }
    return null;
  };

  const handleSave = async () => {
    const validationError = validateDraft();
    if (validationError) {
      setError(validationError);
      return;
    }

    const qtyCap = parseLimit(draft.qtyCap);
    const perCustomerCap = parseLimit(draft.perCustomerCap);
    if (qtyCap === "invalid" || perCustomerCap === "invalid") {
      setError(t("tickets.errors.limitInvalid"));
      return;
    }

    const priceNgwee =
      draft.kind === "free_rsvp" ? 0 : zmwDecimalToNgwee(draft.priceZmw.replace(/,/g, ""));
    const payload = {
      kind: draft.kind,
      name: draft.name.trim(),
      price_ngwee: priceNgwee,
      qty_cap: qtyCap,
      per_customer_cap: perCustomerCap,
      attendee_named: draft.attendeeNamed,
      perks: draft.perks.trim() || null,
    };

    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      if (editingId) {
        await ticketsClient.updateTicketType(editingId, payload);
      } else {
        await ticketsClient.createTicketType(eventId, payload);
      }
      setNotice(t("tickets.saved"));
      resetForm();
      await loadTypes();
    } catch (caught) {
      setError(eventErrorText(caught, t, "tickets.errors.saveFailed"));
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (typeId: string) => {
    if (!window.confirm(t("tickets.actions.confirmDelete"))) {
      return;
    }
    setSaving(true);
    setError(null);
    try {
      await ticketsClient.deleteTicketType(typeId);
      setNotice(t("tickets.deleted"));
      if (editingId === typeId) {
        resetForm();
      }
      await loadTypes();
    } catch (caught) {
      setError(eventErrorText(caught, t, "tickets.errors.deleteFailed"));
    } finally {
      setSaving(false);
    }
  };

  if (sessionLoading || loading) {
    return (
      <div className="flex min-h-[40vh] items-center justify-center">
        <Spinner label={t("tickets.loading")} />
        <span className="sr-only">{t("tickets.loading")}</span>
      </div>
    );
  }

  if (!session) {
    return (
      <p className="text-sm text-muted" role="status">
        {t("tickets.errors.unauthorized")}
      </p>
    );
  }

  if (error && !types.length && !loading && !showForm) {
    return (
      <VendorErrorState
        title={error}
        retryLabel={tCommon("common.retry")}
        data-testid="tickets-config-error-state"
        onRetry={() => void loadTypes()}
      />
    );
  }

  // Next to Save while the form is open, so it is on screen on a phone.
  const errorNote = error ? (
    <p className="rounded-md bg-danger/10 px-3 py-2 text-sm text-danger" role="alert">
      {error}
    </p>
  ) : null;

  return (
    <div className="flex min-w-0 max-w-full flex-col gap-4 overflow-x-clip">
      <div className="flex flex-col gap-1">
        <h1 className="font-display text-xl font-semibold">{t("tickets.heading")}</h1>
        <p className="text-sm text-muted">{t("tickets.subheading")}</p>
      </div>

      <Link
        href={`/${locale}/events/${eventId}/edit`}
        className="inline-flex min-h-11 items-center text-sm font-medium text-primary underline-offset-2 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2"
      >
        {t("tickets.backToEvent")}
      </Link>

      {standing?.approval_required ? (
        <EventApprovalNote
          status={standing.event.status}
          approval={standing.event.approval ?? null}
          reason={standing.event.approval_reason ?? null}
          approvalRequired
        />
      ) : null}
      {standing?.paid_tickets_live === false && types.some((type) => type.kind !== "free_rsvp") ? (
        <p className="rounded-md bg-bg-2 px-3 py-2 text-sm text-text-2" role="status">
          {t("tickets.paidNotOpen")}
        </p>
      ) : null}
      {showForm ? null : errorNote}
      {notice ? (
        <p className="rounded-md bg-primary/10 px-3 py-2 text-sm text-primary" role="status">
          {notice}
        </p>
      ) : null}

      {types.length === 0 && !showForm ? (
        <p className="text-sm text-muted">{t("tickets.empty")}</p>
      ) : (
        <ul className="flex flex-col gap-3">
          {types.map((type) => (
            <li key={type.id} className="rounded-lg border border-border bg-surface p-3 shadow-sm">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <p className="font-medium">{type.name}</p>
                  <p className="text-sm text-muted">
                    {type.kind === "free_rsvp" ? formatK(0) : formatK(type.price_ngwee)}
                  </p>
                  <p className="text-xs text-muted">
                    {t("tickets.fields.soldLabel", {
                      count: type.tickets_sold,
                    })}
                  </p>
                  {type.attendee_named ? (
                    <p className="text-xs font-medium text-primary">
                      {t("tickets.fields.attendeeNamedBadge")}
                    </p>
                  ) : null}
                </div>
                <div className="flex shrink-0 gap-2">
                  <Button
                    type="button"
                    variant="secondary"
                    className="min-h-11"
                    onClick={() => startEdit(type)}
                    loadingLabel=""
                  >
                    {t("tickets.actions.edit")}
                  </Button>
                  <Button
                    type="button"
                    variant="ghost"
                    className="min-h-11"
                    disabled={saving || type.tickets_sold > 0}
                    onClick={() => void handleDelete(type.id)}
                    loadingLabel=""
                  >
                    {t("tickets.actions.delete")}
                  </Button>
                </div>
              </div>
              <div className="mt-2 flex flex-wrap gap-2">
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() =>
                    setAllocationTypeId((current) => (current === type.id ? null : type.id))
                  }
                  loadingLabel=""
                >
                  {t("tickets.allocation.toggle")}
                </Button>
                {type.kind !== "free_rsvp" ? (
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    onClick={() =>
                      setPricingTypeId((current) => (current === type.id ? null : type.id))
                    }
                    loadingLabel=""
                  >
                    {t("tickets.pricing.toggle")}
                  </Button>
                ) : null}
              </div>
              {allocationTypeId === type.id ? (
                <AllocationEditor
                  locale={locale}
                  ticketTypeId={type.id}
                  ticketsClient={ticketsClient}
                />
              ) : null}
              {pricingTypeId === type.id && type.kind !== "free_rsvp" ? (
                <PricingEditor ticketTypeId={type.id} ticketsClient={ticketsClient} />
              ) : null}
            </li>
          ))}
        </ul>
      )}

      {showForm ? (
        <section className="rounded-lg border border-border bg-surface p-4 shadow-sm">
          <div className="flex flex-col gap-3">
            <label className="flex items-start gap-2 text-sm text-text">
              <input
                type="checkbox"
                checked={draft.kind === "free_rsvp"}
                onChange={(event) => handleKindChange(event.target.checked ? "free_rsvp" : "fixed")}
                className="mt-0.5 h-4 w-4"
              />
              <span>
                <span className="font-medium">{t("tickets.fields.isFreeLabel")}</span>
                <span className="block text-xs text-text-3">{t("tickets.fields.isFreeHint")}</span>
              </span>
            </label>
            <FormField label={t("tickets.fields.kindLabel")}>
              <Select
                value={draft.kind}
                onChange={(event) => handleKindChange(event.target.value as TicketKind)}
              >
                <option value="fixed">{t("tickets.fields.kindFixed")}</option>
                <option value="tier">{t("tickets.fields.kindTier")}</option>
                <option value="free_rsvp">{t("tickets.fields.kindFreeRsvp")}</option>
              </Select>
            </FormField>

            <FormField label={t("tickets.fields.nameLabel")}>
              <Input
                value={draft.name}
                onChange={(event) => setDraft((c) => ({ ...c, name: event.target.value }))}
                placeholder={t("tickets.fields.namePlaceholder")}
              />
            </FormField>

            <FormField
              label={t("tickets.fields.priceLabel")}
              helpText={
                draft.kind === "free_rsvp"
                  ? t("tickets.fields.priceFreeHelp")
                  : t("tickets.fields.priceHelp")
              }
            >
              <Input
                inputMode="decimal"
                value={draft.kind === "free_rsvp" ? "0.00" : draft.priceZmw}
                onChange={(event) => setDraft((c) => ({ ...c, priceZmw: event.target.value }))}
                placeholder={t("tickets.fields.pricePlaceholder")}
                disabled={draft.kind === "free_rsvp"}
              />
            </FormField>

            <FormField
              label={t("tickets.fields.qtyCapLabel")}
              helpText={t("tickets.fields.qtyCapHelp")}
            >
              <Input
                inputMode="numeric"
                value={draft.qtyCap}
                onChange={(event) => setDraft((c) => ({ ...c, qtyCap: event.target.value }))}
                placeholder={t("tickets.fields.qtyCapPlaceholder")}
              />
            </FormField>

            <FormField
              label={t("tickets.fields.perCustomerCapLabel")}
              helpText={t("tickets.fields.perCustomerCapHelp")}
            >
              <Input
                inputMode="numeric"
                value={draft.perCustomerCap}
                onChange={(event) =>
                  setDraft((c) => ({
                    ...c,
                    perCustomerCap: event.target.value,
                  }))
                }
                placeholder={t("tickets.fields.perCustomerCapPlaceholder")}
              />
            </FormField>

            <label className="flex items-start gap-2 text-sm">
              <input
                type="checkbox"
                className="mt-0.5 h-4 w-4 rounded border-border"
                checked={draft.attendeeNamed}
                onChange={(event) =>
                  setDraft((c) => ({
                    ...c,
                    attendeeNamed: event.target.checked,
                  }))
                }
              />
              <span className="flex flex-col gap-0.5">
                <span className="font-medium">{t("tickets.fields.attendeeNamedLabel")}</span>
                <span className="text-xs text-muted">{t("tickets.fields.attendeeNamedHelp")}</span>
              </span>
            </label>

            <FormField
              label={t("tickets.fields.perksLabel")}
              helpText={t("tickets.fields.perksHelp")}
            >
              <Input
                value={draft.perks}
                onChange={(event) => setDraft((c) => ({ ...c, perks: event.target.value }))}
                placeholder={t("tickets.fields.perksPlaceholder")}
              />
            </FormField>

            {errorNote}
            <div className="flex gap-2 pt-1">
              <Button
                type="button"
                onClick={() => void handleSave()}
                disabled={saving}
                loading={saving}
                loadingLabel={t("tickets.saving")}
              >
                {t("tickets.actions.save")}
              </Button>
              <Button
                type="button"
                variant="ghost"
                onClick={resetForm}
                disabled={saving}
                loadingLabel=""
              >
                {t("tickets.actions.cancel")}
              </Button>
            </div>
          </div>
        </section>
      ) : (
        <Button
          type="button"
          className="min-h-11 w-full sm:w-auto"
          onClick={startCreate}
          loadingLabel=""
        >
          {t("tickets.addType")}
        </Button>
      )}
    </div>
  );
}
