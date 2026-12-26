"use client";

import { glassClass } from "@vergeo/ui/src/glass";
import { emitToastKey } from "@vergeo/ui/src/toast";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useState } from "react";

import { configApi, type FeatureFlag } from "./api";
import { ConfirmDiffDialog } from "./ConfirmDiffDialog";
import { isDangerousFeatureFlag } from "./flag-editor-danger";
import { groupFlags, isMoneyAffectingFlag } from "./flag-metadata";

const FOCUS_RING = "focus-visible:outline-none focus-visible:shadow-focusRing";

export function FlagEditor() {
  const t = useTranslations("admin.config");
  const [rows, setRows] = useState<FeatureFlag[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState<{
    flag: string;
    from: boolean;
    to: boolean;
  } | null>(null);
  const [confirmError, setConfirmError] = useState<string | null>(null);
  const [submittingFlag, setSubmittingFlag] = useState<string | null>(null);

  const grouped = useMemo(() => groupFlags(rows), [rows]);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await configApi.request<FeatureFlag[]>("/admin/config/flags");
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

  const statusLabel = (enabled: boolean) => (enabled ? t("common.enabled") : t("common.disabled"));

  const requestToggle = (flag: string, from: boolean, to: boolean) => {
    if (from === to || pending !== null || submittingFlag !== null) {
      return;
    }
    setConfirmError(null);
    setPending({ flag, from, to });
  };

  const commitToggle = async () => {
    if (!pending) {
      return;
    }
    setConfirmError(null);
    setSubmittingFlag(pending.flag);
    try {
      await configApi.request(`/admin/config/flags/${pending.flag}`, {
        method: "PATCH",
        body: JSON.stringify({ enabled: pending.to }),
      });
    } catch {
      setConfirmError(t("flags.saveError"));
      emitToastKey("actionFailed", { type: "error" });
      return;
    } finally {
      setSubmittingFlag(null);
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
          className="inline-flex min-h-11 items-center rounded-md border border-border px-4 text-sm"
          onClick={() => void load()}
        >
          {t("common.retry")}
        </button>
      </div>
    );
  }

  return (
    <div className="min-w-0 max-w-full space-y-6" data-testid="config-flag-editor">
      <p
        role="status"
        data-testid="flags-money-status-strip"
        className={`rounded-md px-3 py-2 text-sm text-text ${glassClass("bar")}`}
      >
        {t("flags.moneyHint")}
      </p>
      {grouped.map(({ key, items }) => (
        <section key={key} className="space-y-3" aria-labelledby={`flag-group-${key}`}>
          <h2 id={`flag-group-${key}`} className="text-sm font-semibold text-text">
            {t(`flags.groups.${key}`)}
          </h2>
          <div className="space-y-3">
            {items.map((row) => {
              const isPendingRow = pending?.flag === row.flag;
              const checked = isPendingRow ? pending.to : row.enabled;
              const toggleDisabled =
                (pending !== null && !isPendingRow) ||
                submittingFlag === row.flag ||
                (pending !== null && isPendingRow);

              return (
                <div
                  key={row.flag}
                  className="flex min-w-0 flex-col gap-2 rounded-md border border-border bg-surface p-3 sm:flex-row sm:items-center sm:justify-between"
                >
                  <div className="min-w-0 space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <p
                        id={`flag-label-${row.flag}`}
                        className="break-all font-mono text-sm text-text"
                      >
                        {row.flag}
                      </p>
                      {isMoneyAffectingFlag(row.flag) ? (
                        <span className="rounded-full bg-danger/10 px-2 py-0.5 text-xs font-medium text-danger">
                          {t("flags.riskMoney")}
                        </span>
                      ) : null}
                    </div>
                    {row.description ? (
                      <p className="text-xs text-muted">{row.description}</p>
                    ) : null}
                  </div>
                  <label className="inline-flex min-h-11 items-center gap-2">
                    <input
                      type="checkbox"
                      role="switch"
                      data-testid={`flag-switch-${row.flag}`}
                      aria-labelledby={`flag-label-${row.flag}`}
                      className={`size-5 ${FOCUS_RING}`}
                      checked={checked}
                      disabled={toggleDisabled}
                      onChange={(event) =>
                        requestToggle(row.flag, row.enabled, event.target.checked)
                      }
                    />
                    <span className="text-sm">{statusLabel(checked)}</span>
                  </label>
                </div>
              );
            })}
          </div>
        </section>
      ))}

      <ConfirmDiffDialog
        open={pending !== null}
        dangerous={
          pending
            ? isDangerousFeatureFlag(pending.flag) || isMoneyAffectingFlag(pending.flag)
            : false
        }
        subject={pending?.flag}
        fromLabel={t("confirm.from")}
        toLabel={t("confirm.to")}
        fromValue={pending ? statusLabel(pending.from) : ""}
        toValue={pending ? statusLabel(pending.to) : ""}
        error={confirmError}
        onCancel={() => {
          setPending(null);
          setConfirmError(null);
        }}
        onConfirm={commitToggle}
      />
    </div>
  );
}
