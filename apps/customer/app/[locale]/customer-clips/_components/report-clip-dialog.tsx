"use client";

import { useSession } from "@vergeo/auth/use-session";
import { glassClass } from "@vergeo/ui/src/glass";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";

import { createCustomerClipsClient } from "../../../../lib/customer-clips/client";

const REPORT_REASONS = ["spam", "harassment", "nudity", "violence", "minor", "other"] as const;

type ReportState = "idle" | "submitting" | "done" | "duplicate" | "error";

export function ReportClipDialog({
  clipId,
  open,
  onClose,
}: {
  clipId: string;
  open: boolean;
  onClose: () => void;
}) {
  const t = useTranslations("customerClips");
  const titleId = useId();
  const dialogRef = useRef<HTMLDivElement | null>(null);
  const { session } = useSession();
  const getToken = useCallback(() => session?.access_token ?? null, [session?.access_token]);
  const client = useMemo(() => createCustomerClipsClient(getToken), [getToken]);

  const [reason, setReason] = useState<(typeof REPORT_REASONS)[number]>("spam");
  const [details, setDetails] = useState("");
  const [state, setState] = useState<ReportState>("idle");

  useEffect(() => {
    if (!open) {
      setState("idle");
      setDetails("");
      setReason("spam");
    }
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose, open]);

  const submit = useCallback(async () => {
    if (!session) return;
    setState("submitting");
    try {
      await client.report(clipId, {
        reason,
        details: details.trim() || null,
      });
      setState("done");
    } catch (error) {
      const code = (error as { code?: string })?.code ?? "";
      if (code === "duplicate_report" || code === "report_duplicate") {
        setState("duplicate");
      } else {
        setState("error");
      }
    }
  }, [client, clipId, details, reason, session]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-end justify-center bg-black/50 p-4 motion-safe:animate-in sm:items-center"
      role="presentation"
      onClick={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        data-testid="customer-clip-report-dialog"
        className={`w-full max-w-md rounded-2xl border border-border bg-surface p-4 shadow-xl ${glassClass("overlay")}`}
        onClick={(event) => event.stopPropagation()}
      >
        <h2 id={titleId} className="text-h3 font-semibold text-text">
          {t("report.title")}
        </h2>
        <p className="mt-1 text-sm text-muted">{t("report.body")}</p>

        {state === "done" ? (
          <p
            role="status"
            data-testid="customer-clip-report-done"
            className="mt-4 text-sm text-success"
          >
            {t("report.done")}
          </p>
        ) : state === "duplicate" ? (
          <p
            role="status"
            data-testid="customer-clip-report-duplicate"
            className="mt-4 text-sm text-text"
          >
            {t("report.duplicate")}
          </p>
        ) : (
          <form
            className="mt-4 flex flex-col gap-3"
            onSubmit={(event) => {
              event.preventDefault();
              void submit();
            }}
          >
            <label className="flex flex-col gap-1 text-sm text-text" htmlFor="report-reason">
              {t("report.reasonLabel")}
              <select
                id="report-reason"
                data-testid="customer-clip-report-reason"
                value={reason}
                onChange={(event) =>
                  setReason(event.target.value as (typeof REPORT_REASONS)[number])
                }
                className="min-h-11 rounded-2 border border-border bg-surface px-3 py-2"
              >
                {REPORT_REASONS.map((key) => (
                  <option key={key} value={key}>
                    {t(`report.reasons.${key}`)}
                  </option>
                ))}
              </select>
            </label>

            <label className="flex flex-col gap-1 text-sm text-text" htmlFor="report-details">
              {t("report.detailsLabel")}
              <textarea
                id="report-details"
                data-testid="customer-clip-report-details"
                value={details}
                maxLength={500}
                placeholder={t("report.detailsPlaceholder")}
                onChange={(event) => setDetails(event.target.value)}
                className="min-h-20 rounded-2 border border-border bg-surface p-2"
              />
            </label>

            {state === "error" ? (
              <p
                role="alert"
                data-testid="customer-clip-report-error"
                className="text-sm text-danger"
              >
                {t("report.error")}
              </p>
            ) : null}

            <div className="flex flex-wrap gap-2 pt-1">
              <button
                type="button"
                onClick={onClose}
                className="tap min-h-11 rounded-full border border-border bg-surface px-4 py-2 text-sm text-text"
              >
                {t("report.cancel")}
              </button>
              <button
                type="submit"
                disabled={state === "submitting" || !session}
                data-testid="customer-clip-report-submit"
                className="tap min-h-11 rounded-full bg-primary px-4 py-2 text-sm font-medium text-[var(--primary-btn-fg)] disabled:opacity-50"
              >
                {state === "submitting" ? t("report.submitting") : t("report.submit")}
              </button>
            </div>
          </form>
        )}

        {state === "done" || state === "duplicate" ? (
          <button
            type="button"
            className="tap mt-4 min-h-11 rounded-full bg-primary px-4 py-2 text-sm font-medium text-[var(--primary-btn-fg)]"
            onClick={onClose}
          >
            {t("report.cancel")}
          </button>
        ) : null}
      </div>
    </div>
  );
}
