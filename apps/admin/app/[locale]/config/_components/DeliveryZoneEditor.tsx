"use client";

import { emitToastKey } from "@vergeo/ui/src/toast";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";

import { configApi, type DeliveryZone } from "./api";

const FOCUS_RING = "focus-visible:outline-none focus-visible:shadow-focusRing";

export function DeliveryZoneEditor() {
  const t = useTranslations("admin.config");
  const [rows, setRows] = useState<DeliveryZone[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await configApi.request<DeliveryZone[]>("/admin/config/delivery-zones");
      setRows(data);
    } catch {
      setError(t("common.error"));
    } finally {
      setLoading(false);
    }
  }, [t]);

  useEffect(() => {
    void load();
  }, [load]);

  const saveRow = async (zone: DeliveryZone) => {
    try {
      await configApi.request(`/admin/config/delivery-zones/${zone.zone_key}`, {
        method: "PATCH",
        body: JSON.stringify({
          label: zone.label,
          fee_ngwee: zone.fee_ngwee,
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

  const updateRow = (index: number, patch: Partial<DeliveryZone>) => {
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

  const zoneCard = (row: DeliveryZone, index: number) => {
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
          {t("deliveryZones.feeNgwee")}
          <input
            id={feeId}
            type="number"
            min={0}
            className={`min-h-11 w-full rounded-md border border-border px-2 font-mono ${FOCUS_RING}`}
            value={row.fee_ngwee}
            onChange={(event) => updateRow(index, { fee_ngwee: Number(event.target.value) })}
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
          onClick={() => void saveRow(row)}
        >
          {t("common.save")}
        </button>
      </div>
    );
  };

  return (
    <div className="min-w-0 max-w-full space-y-3" data-testid="delivery-zone-editor">
      {rows.map((row, index) => zoneCard(row, index))}
      <div className="hidden overflow-x-auto sm:block">
        <table className="min-w-full text-left text-sm">
          <thead className="border-b border-border text-xs uppercase text-muted">
            <tr>
              <th className="px-2 py-2">{t("deliveryZones.zoneKey")}</th>
              <th className="px-2 py-2">{t("common.label")}</th>
              <th className="px-2 py-2">{t("deliveryZones.feeNgwee")}</th>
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
                    type="number"
                    min={0}
                    aria-label={t("deliveryZones.feeNgwee")}
                    className={`min-h-11 w-full max-w-[7rem] rounded-md border border-border px-2 font-mono ${FOCUS_RING}`}
                    value={row.fee_ngwee}
                    onChange={(event) =>
                      updateRow(index, { fee_ngwee: Number(event.target.value) })
                    }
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
                    onClick={() => void saveRow(row)}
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
