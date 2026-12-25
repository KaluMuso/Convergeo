"use client";

import { emitToastKey } from "@vergeo/ui/src/toast";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";

import { configApi, type PlatformConfigEntry } from "./api";
import { ConfirmDiffDialog } from "./ConfirmDiffDialog";

const PLATFORM_LABEL_KEYS: Record<string, string> = {
  cod_cap_ngwee: "platform.codCap",
  free_delivery_threshold_ngwee: "platform.freeDelivery",
  reservation_ttl_min: "platform.reservationTtl",
  ai_guest_quota: "platform.aiGuestQuota",
  ai_free_monthly_quota: "platform.aiFreeQuota",
  ai_monthly_cap_usd: "platform.aiCapUsd",
  release_after_delivered_hours: "platform.releaseDelivered",
  release_after_shipped_days: "platform.releaseShipped",
  branch_min_sibling_distance_m: "platform.branchMinDistance",
  plan_annual_discount_pct: "platform.planAnnualDiscount",
  event_verified_organiser_advance_bps: "platform.advanceBps",
  event_advance_min_kyc_tier: "platform.advanceMinKycTier",
  event_advance_min_successful_events: "platform.advanceMinEvents",
  event_advance_repayment_days: "platform.advanceRepaymentDays",
  wa_rate_marketing_usd_micro: "platform.waRateMarketing",
  wa_rate_utility_usd_micro: "platform.waRateUtility",
  wa_rate_authentication_usd_micro: "platform.waRateAuthentication",
  wa_rate_service_usd_micro: "platform.waRateService",
  wa_service_free_monthly: "platform.waServiceFree",
  wa_cap_total_usd_micro: "platform.waCapTotal",
  wa_cap_marketing_usd_micro: "platform.waCapMarketing",
  wa_budget_alert_pct: "platform.waBudgetAlert",
  wa_emergency_cap_pct: "platform.waEmergencyCap",
  wa_unknown_daily_replies: "platform.waUnknownReplies",
};

const DANGEROUS_KEYS = new Set(["cod_cap_ngwee"]);

const FOCUS_RING = "focus-visible:outline-none focus-visible:shadow-focusRing";

export function PlatformEditor() {
  const t = useTranslations("admin.config");
  const [rows, setRows] = useState<PlatformConfigEntry[]>([]);
  const [drafts, setDrafts] = useState<Record<string, number>>({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState<{
    key: string;
    from: number;
    to: number;
  } | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await configApi.request<PlatformConfigEntry[]>("/admin/config/platform");
      setRows(data);
      setDrafts(Object.fromEntries(data.map((row) => [row.key, row.value])));
    } catch {
      setError(t("common.error"));
    } finally {
      setLoading(false);
    }
  }, [t]);

  useEffect(() => {
    void load();
  }, [load]);

  const requestSave = (key: string) => {
    const current = rows.find((row) => row.key === key);
    const next = drafts[key];
    if (current === undefined || next === undefined || next === current.value) {
      return;
    }
    setPending({ key, from: current.value, to: next });
  };

  const commitSave = async () => {
    if (!pending) {
      return;
    }
    try {
      await configApi.request(`/admin/config/platform/${pending.key}`, {
        method: "PATCH",
        body: JSON.stringify({ value: pending.to }),
      });
    } catch (caught) {
      emitToastKey("actionFailed", { type: "error" });
      throw caught;
    }
    emitToastKey("configSaved", { type: "success" });
    setPending(null);
    await load();
  };

  if (loading) {
    return <p className="text-sm text-muted">{t("common.loading")}</p>;
  }

  if (error) {
    return (
      <div className="space-y-2">
        <p className="text-sm text-danger">{error}</p>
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

  return (
    <div className="min-w-0 max-w-full space-y-4" data-testid="platform-editor">
      <p className="text-sm text-danger">{t("platform.dangerousHint")}</p>
      <div className="space-y-3">
        {rows.map((row) => {
          const fieldLabel = t(PLATFORM_LABEL_KEYS[row.key] ?? "common.key");
          const inputId = `platform-${row.key}`;
          return (
            <div
              key={row.key}
              className="flex min-w-0 flex-col gap-2 rounded-md border border-border p-3 sm:flex-row sm:items-center sm:justify-between"
            >
              <div className="min-w-0">
                <label htmlFor={inputId} className="text-sm font-medium text-text">
                  {fieldLabel}
                </label>
                <p className="text-xs text-muted">{row.description}</p>
              </div>
              <div className="flex w-full min-w-0 flex-wrap items-center gap-2 sm:w-auto sm:justify-end">
                <input
                  id={inputId}
                  type="number"
                  min={0}
                  aria-label={fieldLabel}
                  className={`min-h-11 w-full max-w-[8rem] rounded-md border border-border px-2 font-mono sm:w-32 ${FOCUS_RING}`}
                  value={drafts[row.key] ?? row.value}
                  onChange={(event) =>
                    setDrafts((prev) => ({
                      ...prev,
                      [row.key]: Number(event.target.value),
                    }))
                  }
                />
                <button
                  type="button"
                  className={`inline-flex min-h-11 items-center rounded-md bg-primary px-3 text-sm font-medium text-[var(--primary-btn-fg)] ${FOCUS_RING}`}
                  onClick={() => requestSave(row.key)}
                >
                  {t("common.save")}
                </button>
              </div>
            </div>
          );
        })}
      </div>

      <ConfirmDiffDialog
        open={pending !== null}
        dangerous={pending ? DANGEROUS_KEYS.has(pending.key) : false}
        fromLabel={t("confirm.from")}
        toLabel={t("confirm.to")}
        fromValue={pending ? String(pending.from) : ""}
        toValue={pending ? String(pending.to) : ""}
        onCancel={() => setPending(null)}
        onConfirm={commitSave}
      />
    </div>
  );
}
