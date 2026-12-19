"use client";

import { emitToastKey } from "@vergeo/ui/src/toast";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";

import { configApi, type FeatureFlag } from "./api";
import { ConfirmDiffDialog } from "./ConfirmDiffDialog";
import { isDangerousFeatureFlag } from "./flag-editor-danger";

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
    <div className="min-w-0 max-w-full space-y-3" data-testid="config-flag-editor">
      {rows.map((row) => {
        const isPendingRow = pending?.flag === row.flag;
        const checked = isPendingRow ? pending.to : row.enabled;
        const toggleDisabled =
          (pending !== null && !isPendingRow) ||
          submittingFlag === row.flag ||
          (pending !== null && isPendingRow);

        return (
          <div
            key={row.flag}
            className="flex min-w-0 flex-col gap-2 rounded-md border border-border p-3 sm:flex-row sm:items-center sm:justify-between"
          >
            <div className="min-w-0">
              <p id={`flag-label-${row.flag}`} className="break-all font-mono text-sm text-text">
                {row.flag}
              </p>
              <p className="text-xs text-muted">{row.description}</p>
            </div>
            <label className="inline-flex min-h-11 items-center gap-2">
              <input
                type="checkbox"
                role="switch"
                data-testid={`flag-toggle-${row.flag}`}
                aria-labelledby={`flag-label-${row.flag}`}
                checked={checked}
                disabled={toggleDisabled}
                className={`size-5 ${FOCUS_RING}`}
                onChange={(event) => requestToggle(row.flag, row.enabled, event.target.checked)}
              />
              <span className="text-sm">{statusLabel(checked)}</span>
            </label>
          </div>
        );
      })}

      <ConfirmDiffDialog
        open={pending !== null}
        dangerous={pending ? isDangerousFeatureFlag(pending.flag) : false}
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
