"use client";

import { emitToastKey } from "@vergeo/ui/src/toast";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";

import { AdminLoadFailure } from "../../_components/AdminLoadFailure";
import { LoadingBlock } from "../../_components/StateBlocks";

import { configApi, type PlatformTpin } from "./api";
import { parseTpinInput } from "./platform-tpin";

const actionButton =
  "inline-flex min-h-11 items-center rounded-md border border-border px-4 text-sm focus-visible:outline-none focus-visible:shadow-focusRing";

/** Convergeo's own Turnover Tax number (King enters it). Solid form surface, no glass. */
export function PlatformTpinEditor() {
  const t = useTranslations("admin.config");
  const [current, setCurrent] = useState<string | null>(null);
  const [value, setValue] = useState("");
  const [reason, setReason] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [fieldError, setFieldError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await configApi.request<PlatformTpin>("/admin/config/platform-tpin");
      setCurrent(data.tpin);
      setValue(data.tpin ?? "");
    } catch {
      setError(t("common.error"));
    } finally {
      setLoading(false);
    }
  }, [t]);

  useEffect(() => {
    void load();
  }, [load]);

  const save = async (clear: boolean) => {
    const parsed = clear ? { ok: true as const, tpin: null } : parseTpinInput(value);
    if (!parsed.ok) {
      setFieldError(t("platformTpin.invalid"));
      return;
    }
    if (reason.trim().length < 3) {
      setFieldError(t("platformTpin.reasonRequired"));
      return;
    }
    setFieldError(null);
    setSaving(true);
    try {
      const data = await configApi.request<PlatformTpin>("/admin/config/platform-tpin", {
        method: "PUT",
        body: JSON.stringify({ tpin: parsed.tpin, reason: reason.trim() }),
      });
      setCurrent(data.tpin);
      setValue(data.tpin ?? "");
      setReason("");
      emitToastKey("configSaved", { type: "success" });
    } catch {
      emitToastKey("actionFailed", { type: "error" });
    } finally {
      setSaving(false);
    }
  };

  if (loading) {
    return <LoadingBlock label={t("common.loading")} rows={3} />;
  }

  if (error) {
    return (
      <AdminLoadFailure
        permissionDenied={false}
        message={error}
        retryLabel={t("common.retry")}
        onRetry={() => void load()}
      />
    );
  }

  const parsedValue = parseTpinInput(value);
  const unchanged = parsedValue.ok && parsedValue.tpin === current;

  return (
    <form
      className="min-w-0 space-y-4"
      data-testid="platform-tpin-editor"
      onSubmit={(event) => {
        event.preventDefault();
        void save(false);
      }}
    >
      <p className="text-sm text-muted">
        {t("platformTpin.current")}: <strong>{current ?? t("platformTpin.notSet")}</strong>
      </p>
      <label className="block space-y-1">
        <span className="block text-sm font-medium text-text">{t("platformTpin.label")}</span>
        <input
          type="text"
          inputMode="numeric"
          autoComplete="off"
          maxLength={14}
          value={value}
          onChange={(event) => setValue(event.target.value)}
          aria-invalid={fieldError ? true : undefined}
          className="min-h-11 w-full max-w-full rounded-md border border-border bg-surface px-3 text-base text-text focus-visible:outline-none focus-visible:shadow-focusRing"
        />
      </label>
      <label className="block space-y-1">
        <span className="block text-sm font-medium text-text">{t("platformTpin.reasonLabel")}</span>
        <input
          type="text"
          autoComplete="off"
          maxLength={500}
          value={reason}
          onChange={(event) => setReason(event.target.value)}
          className="min-h-11 w-full max-w-full rounded-md border border-border bg-surface px-3 text-base text-text focus-visible:outline-none focus-visible:shadow-focusRing"
        />
        <span className="block text-xs text-muted">{t("platformTpin.reasonHint")}</span>
      </label>
      {fieldError ? (
        <p role="alert" className="text-sm text-danger">
          {fieldError}
        </p>
      ) : null}
      <div className="flex flex-wrap gap-2">
        <button
          type="submit"
          disabled={saving || unchanged}
          className={`${actionButton} border-transparent bg-primary font-semibold text-[var(--primary-btn-fg)] disabled:opacity-50`}
        >
          {saving ? t("platformTpin.saving") : t("platformTpin.save")}
        </button>
        {current ? (
          <button
            type="button"
            disabled={saving}
            onClick={() => void save(true)}
            className={`${actionButton} text-text disabled:opacity-50`}
          >
            {t("platformTpin.clear")}
          </button>
        ) : null}
      </div>
    </form>
  );
}
