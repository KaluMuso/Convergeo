"use client";

import { emitToastKey } from "@vergeo/ui/src/toast";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";

import { ConfirmModal } from "../../_components/ConfirmModal";
import { ngweeToKwachaInput, parseKwachaToNgwee } from "../../home-feed/_components/feed-admin-api";

import { configApi, type DeliveryZone } from "./api";

/** A zone row as typed: the fee is kept as text so a blank box is never read as free. */
type ZoneDraft = DeliveryZone & { feeText: string };

type PendingSave = { zone: ZoneDraft; fee: number; off: boolean; free: boolean };

/**
 * Kwacha text to ngwee. A comma is accepted only as thousands grouping ("1,250"), so a
 * decimal comma ("25,50") is refused instead of being read as K2,550.
 */
function parseFee(text: string): number | null {
  const trimmed = text.trim();
  if (trimmed.includes(",") && !/^\d{1,3}(,\d{3})+(\.\d{1,2})?$/.test(trimmed)) return null;
  return parseKwachaToNgwee(trimmed);
}

function toDraft(zone: DeliveryZone): ZoneDraft {
  return { ...zone, feeText: ngweeToKwachaInput(zone.fee_ngwee) };
}

const FOCUS_RING = "focus-visible:outline-none focus-visible:shadow-focusRing";

export function DeliveryZoneEditor() {
  const t = useTranslations("admin.config");
  const [rows, setRows] = useState<ZoneDraft[]>([]);
  const [saved, setSaved] = useState<Record<string, DeliveryZone>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [pending, setPending] = useState<PendingSave | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await configApi.request<DeliveryZone[]>("/admin/config/delivery-zones");
      setRows(data.map(toDraft));
      setSaved(Object.fromEntries(data.map((zone) => [zone.zone_key, zone])));
    } catch {
      setError(t("common.error"));
    } finally {
      setLoading(false);
    }
  }, [t]);

  useEffect(() => {
    void load();
  }, [load]);

  const requestSave = (zone: ZoneDraft) => {
    setFormError(null);
    if (zone.feeText.trim() === "") {
      setFormError(t("deliveryZones.feeRequired", { zone: zone.zone_key }));
      return;
    }
    const fee = parseFee(zone.feeText);
    if (fee === null) {
      setFormError(t("deliveryZones.feeInvalid", { zone: zone.zone_key }));
      return;
    }
    const before = saved[zone.zone_key];
    const off = Boolean(before?.active) && !zone.active;
    const free = fee === 0 && (before?.fee_ngwee ?? 0) > 0;
    if (off || free) {
      setPending({ zone, fee, off, free });
    } else {
      void saveRow(zone, fee).catch(() => undefined);
    }
  };

  const saveRow = async (zone: ZoneDraft, feeNgwee: number) => {
    try {
      await configApi.request(`/admin/config/delivery-zones/${zone.zone_key}`, {
        method: "PATCH",
        body: JSON.stringify({
          label: zone.label,
          fee_ngwee: feeNgwee,
          active: zone.active,
        }),
      });
    } catch (caught) {
      emitToastKey("actionFailed", { type: "error" });
      throw caught;
    }
    emitToastKey("configSaved", { type: "success" });
    await load();
  };

  const updateRow = (index: number, patch: Partial<ZoneDraft>) => {
    setRows((prev) => prev.map((item, i) => (i === index ? { ...item, ...patch } : item)));
  };

  if (loading) {
    return (
      <p className="text-sm text-muted" data-testid="delivery-zones-loading">
        {t("common.loading")}
      </p>
    );
  }

  if (error) {
    return (
      <div className="space-y-2" data-testid="delivery-zones-error">
        <p role="alert" className="text-sm text-danger">
          {error}
        </p>
        <button
          type="button"
          className={`inline-flex min-h-11 items-center rounded-md border border-border px-4 text-sm ${FOCUS_RING}`}
          onClick={() => void load()}
        >
          {t("common.retry")}
        </button>
      </div>
    );
  }

  if (rows.length === 0) {
    return (
      <p className="text-sm text-muted" data-testid="delivery-zones-empty">
        {t("deliveryZones.empty")}
      </p>
    );
  }

  const zoneCard = (row: ZoneDraft, index: number) => {
    const labelId = `zone-label-${row.zone_key}`;
    const feeId = `zone-fee-${row.zone_key}`;
    const activeId = `zone-active-${row.zone_key}`;
    return (
      <div
        key={row.zone_key}
        className="flex flex-col gap-3 rounded-md border border-border p-3 sm:hidden"
        data-testid={`delivery-zone-card-${row.zone_key}`}
      >
        <p className="m-0 font-mono text-sm text-text">{row.zone_key}</p>
        <label className="flex flex-col gap-1 text-sm" htmlFor={labelId}>
          {t("common.label")}
          <input
            id={labelId}
            className={`min-h-11 w-full rounded-md border border-border px-2 ${FOCUS_RING}`}
            value={row.label}
            onChange={(event) => updateRow(index, { label: event.target.value })}
          />
        </label>
        <label className="flex flex-col gap-1 text-sm" htmlFor={feeId}>
          {t("deliveryZones.feeKwacha")}
          <input
            id={feeId}
            type="text"
            inputMode="decimal"
            className={`min-h-11 w-full rounded-md border border-border px-2 font-mono ${FOCUS_RING}`}
            value={row.feeText}
            onChange={(event) => updateRow(index, { feeText: event.target.value })}
          />
        </label>
        <label className="inline-flex min-h-11 items-center gap-2 text-sm" htmlFor={activeId}>
          <input
            id={activeId}
            type="checkbox"
            checked={row.active}
            onChange={(event) => updateRow(index, { active: event.target.checked })}
            className={`size-5 ${FOCUS_RING}`}
          />
          <span>{row.active ? t("common.active") : t("common.inactive")}</span>
        </label>
        <button
          type="button"
          className={`inline-flex min-h-11 w-full items-center justify-center rounded-md bg-primary px-3 text-sm font-medium text-[var(--primary-btn-fg)] ${FOCUS_RING}`}
          onClick={() => requestSave(row)}
        >
          {t("common.save")}
        </button>
      </div>
    );
  };

  return (
    <div className="min-w-0 max-w-full space-y-3" data-testid="delivery-zone-editor">
      {formError ? (
        <p role="alert" className="text-sm text-danger" data-testid="delivery-zone-form-error">
          {formError}
        </p>
      ) : null}
      <ConfirmModal
        open={pending !== null}
        title={t("deliveryZones.confirmTitle", { zone: pending?.zone.zone_key ?? "" })}
        summary={
          <div className="space-y-2">
            {pending?.off ? (
              <p>{t("deliveryZones.confirmOff", { zone: pending.zone.zone_key })}</p>
            ) : null}
            {pending?.free ? (
              <p>{t("deliveryZones.confirmFree", { zone: pending.zone.zone_key })}</p>
            ) : null}
          </div>
        }
        confirmLabel={t("common.confirm")}
        destructive
        onConfirm={async () => {
          if (!pending) return false;
          try {
            await saveRow(pending.zone, pending.fee);
          } catch {
            return false;
          }
        }}
        onClose={() => setPending(null)}
        data-testid="delivery-zone-confirm"
      />
      {rows.map((row, index) => zoneCard(row, index))}
      <div className="hidden overflow-x-auto sm:block">
        <table className="min-w-full text-left text-sm">
          <thead className="border-b border-border text-xs uppercase text-muted">
            <tr>
              <th className="px-2 py-2">{t("deliveryZones.zoneKey")}</th>
              <th className="px-2 py-2">{t("common.label")}</th>
              <th className="px-2 py-2">{t("deliveryZones.feeKwacha")}</th>
              <th className="px-2 py-2">{t("deliveryZones.active")}</th>
              <th className="px-2 py-2" />
            </tr>
          </thead>
          <tbody>
            {rows.map((row, index) => (
              <tr key={row.zone_key} className="border-b border-border">
                <td className="px-2 py-3 font-mono">{row.zone_key}</td>
                <td className="px-2 py-3">
                  <input
                    aria-label={t("common.label")}
                    className={`min-h-11 w-full max-w-full rounded-md border border-border px-2 ${FOCUS_RING}`}
                    value={row.label}
                    onChange={(event) => updateRow(index, { label: event.target.value })}
                  />
                </td>
                <td className="px-2 py-3">
                  <input
                    type="text"
                    inputMode="decimal"
                    aria-label={t("deliveryZones.feeKwacha")}
                    className={`min-h-11 w-full max-w-[7rem] rounded-md border border-border px-2 font-mono ${FOCUS_RING}`}
                    value={row.feeText}
                    onChange={(event) => updateRow(index, { feeText: event.target.value })}
                  />
                </td>
                <td className="px-2 py-3">
                  <label className="inline-flex min-h-11 items-center gap-2">
                    <input
                      type="checkbox"
                      checked={row.active}
                      aria-label={t("deliveryZones.active")}
                      onChange={(event) => updateRow(index, { active: event.target.checked })}
                      className={`size-5 ${FOCUS_RING}`}
                    />
                    <span>{row.active ? t("common.active") : t("common.inactive")}</span>
                  </label>
                </td>
                <td className="px-2 py-3">
                  <button
                    type="button"
                    className={`inline-flex min-h-11 items-center rounded-md bg-primary px-3 text-sm font-medium text-[var(--primary-btn-fg)] ${FOCUS_RING}`}
                    onClick={() => requestSave(row)}
                  >
                    {t("common.save")}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
