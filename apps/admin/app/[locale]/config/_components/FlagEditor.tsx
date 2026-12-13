"use client";

import { glassClass } from "@vergeo/ui/src/glass";
import { emitToastKey } from "@vergeo/ui/src/toast";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useState } from "react";

import { configApi, type FeatureFlag } from "./api";
import { ConfirmDiffDialog } from "./ConfirmDiffDialog";
import { groupFlags, isMoneyAffectingFlag } from "./flag-metadata";

type PendingToggle = {
  flag: string;
  from: boolean;
  to: boolean;
};

export function FlagEditor() {
  const t = useTranslations("admin.config");
  const [rows, setRows] = useState<FeatureFlag[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState<PendingToggle | null>(null);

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

  const commitToggle = async (flag: string, enabled: boolean) => {
    try {
      await configApi.request(`/admin/config/flags/${flag}`, {
        method: "PATCH",
        body: JSON.stringify({ enabled }),
      });
    } catch (caught) {
      emitToastKey("actionFailed", { type: "error" });
      throw caught;
    }
    emitToastKey("configSaved", { type: "success" });
    await load();
  };

  const requestToggle = (flag: string, enabled: boolean, current: boolean) => {
    if (enabled === current) {
      return;
    }
    if (isMoneyAffectingFlag(flag)) {
      setPending({ flag, from: current, to: enabled });
      return;
    }
    void commitToggle(flag, enabled);
  };

  const confirmPending = async () => {
    if (!pending) {
      return;
    }
    await commitToggle(pending.flag, pending.to);
    setPending(null);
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
    <div className="space-y-6">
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
            {items.map((row) => (
              <div
                key={row.flag}
                className="flex flex-col gap-2 rounded-md border border-border bg-surface p-3 sm:flex-row sm:items-center sm:justify-between"
              >
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <p className="font-mono text-sm text-text">{row.flag}</p>
                    {isMoneyAffectingFlag(row.flag) ? (
                      <span className="rounded-full bg-danger/10 px-2 py-0.5 text-xs font-medium text-danger">
                        {t("flags.riskMoney")}
                      </span>
                    ) : null}
                  </div>
                  {row.description ? <p className="text-xs text-muted">{row.description}</p> : null}
                </div>
                <label className="inline-flex min-h-11 items-center gap-2">
                  <input
                    type="checkbox"
                    role="switch"
                    data-testid={`flag-switch-${row.flag}`}
                    checked={row.enabled}
                    onChange={(event) => requestToggle(row.flag, event.target.checked, row.enabled)}
                  />
                  <span className="text-sm">{statusLabel(row.enabled)}</span>
                </label>
              </div>
            ))}
          </div>
        </section>
      ))}

      <ConfirmDiffDialog
        open={pending !== null}
        dangerous={pending !== null}
        fromLabel={t("confirm.from")}
        toLabel={t("confirm.to")}
        fromValue={pending ? statusLabel(pending.from) : ""}
        toValue={pending ? statusLabel(pending.to) : ""}
        onCancel={() => setPending(null)}
        onConfirm={confirmPending}
      />
    </div>
  );
}
