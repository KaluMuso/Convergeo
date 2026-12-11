"use client";

import Link from "next/link";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";

import { adminCustomerClipsApi, type CustomerClipDetail } from "./customer-clip-api";
import {
  canApproveCustomerClip,
  canRejectCustomerClip,
  canTakeDownCustomerClip,
  customerDecisionErrorKey,
} from "./customer-clip-review";

export function CustomerClipDecisionPanel({ clipId, locale }: { clipId: string; locale: string }) {
  const t = useTranslations("admin.clips.customer.detail");
  const tActions = useTranslations("admin.clips.customer.actions");
  const tRoot = useTranslations("admin.clips");
  const tEscalation = useTranslations("admin.clips.customer.escalation");

  const [detail, setDetail] = useState<CustomerClipDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [outcome, setOutcome] = useState<string | null>(null);
  const [suspended, setSuspended] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setDetail(await adminCustomerClipsApi.detail(clipId));
    } catch {
      setError(tRoot("error.title"));
    } finally {
      setLoading(false);
    }
  }, [clipId, tRoot]);

  useEffect(() => {
    void load();
  }, [load]);

  const act = useCallback(
    async (action: "approve" | "reject" | "takedown") => {
      setBusy(true);
      setError(null);
      try {
        const result =
          action === "approve"
            ? await adminCustomerClipsApi.approve(clipId)
            : action === "reject"
              ? await adminCustomerClipsApi.reject(clipId, reason)
              : await adminCustomerClipsApi.takedown(clipId, reason);
        setOutcome(result.status);
        setSuspended(Boolean((result as { author_suspended?: boolean }).author_suspended));
        await load();
      } catch (err) {
        setError(tActions(customerDecisionErrorKey((err as { code?: string })?.code)));
      } finally {
        setBusy(false);
      }
    },
    [clipId, load, reason, tActions],
  );

  if (loading) {
    return (
      <p className="text-sm text-muted" data-testid="admin-customer-clip-loading">
        {tRoot("loading")}
      </p>
    );
  }

  if (!detail) {
    return (
      <p role="alert" className="text-sm text-danger">
        {tRoot("error.title")}
      </p>
    );
  }

  const renditions = Object.entries(detail.preview_urls);

  return (
    <section className="flex flex-col gap-4" data-testid="admin-customer-clip-detail">
      <Link href={`/${locale}/clips/customer`} className="text-sm text-primary">
        {t("back")}
      </Link>

      <h1 className="font-serif text-xl text-text">{t("title")}</h1>

      <div className="flex flex-col gap-2">
        <h2 className="text-sm font-medium text-text">{t("preview")}</h2>
        {renditions.length > 0 ? (
          <video
            data-testid="admin-customer-clip-preview"
            src={renditions[0]?.[1]}
            poster={detail.poster_url ?? undefined}
            controls
            preload="none"
            playsInline
            className="max-h-[60vh] w-full rounded-2 bg-bg-2"
          >
            <track kind="captions" />
          </video>
        ) : (
          <p className="text-sm text-muted">{t("mediaProblems", { problems: "—" })}</p>
        )}
        <p className="text-xs text-muted">
          {t("previewExpiry", { minutes: Math.round(detail.preview_expires_in_s / 60) })}
        </p>
      </div>

      <dl className="grid grid-cols-1 gap-2 text-sm">
        <div>
          <dt className="text-muted">{t("author")}</dt>
          <dd className="text-text">{detail.author_label ?? detail.user_id}</dd>
        </div>
        <div>
          <dt className="text-muted">{t("caption")}</dt>
          <dd className="text-text" data-testid="admin-customer-clip-caption">
            {detail.caption ?? "—"}
          </dd>
        </div>
        <div>
          <dt className="text-muted">{t("duration")}</dt>
          <dd className="text-text">{detail.duration_s ? `${detail.duration_s}s` : "—"}</dd>
        </div>
        <div>
          <dt className="text-muted">{t("screenVerdict")}</dt>
          <dd className="text-text">
            {detail.screen_verdict === "passed" ? t("screenPassed") : detail.screen_verdict}
          </dd>
        </div>
        <div>
          <dt className="text-muted">{t("reportCount", { count: detail.report_count })}</dt>
          <dd className="text-text">{t("strikes", { count: detail.strike_count })}</dd>
        </div>
        {detail.rejection_reason ? (
          <div>
            <dt className="text-muted">{t("priorReason")}</dt>
            <dd className="text-text">{detail.rejection_reason}</dd>
          </div>
        ) : null}
      </dl>

      {!detail.media_ready ? (
        <p
          role="alert"
          data-testid="admin-customer-clip-media-problems"
          className="text-sm text-warning"
        >
          {t("mediaProblems", { problems: detail.media_problems.join(", ") })}
        </p>
      ) : null}

      <label className="flex flex-col gap-1 text-sm text-text" htmlFor="customer-clip-reason">
        {tActions("reasonLabel")}
        <textarea
          id="customer-clip-reason"
          value={reason}
          maxLength={1000}
          placeholder={tActions("reasonPlaceholder")}
          data-testid="admin-customer-clip-reason"
          onChange={(event) => setReason(event.target.value)}
          className="min-h-20 rounded-2 border border-border bg-surface p-2"
        />
      </label>

      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          disabled={busy || !canApproveCustomerClip(detail)}
          onClick={() => void act("approve")}
          data-testid="admin-customer-clip-approve"
          className="tap min-h-11 rounded-full bg-primary px-4 py-2 text-sm font-medium text-[var(--primary-btn-fg)] disabled:opacity-50"
        >
          {busy ? tActions("approving") : tActions("approve")}
        </button>
        <button
          type="button"
          disabled={busy || !canRejectCustomerClip(detail, reason)}
          onClick={() => void act("reject")}
          data-testid="admin-customer-clip-reject"
          className="tap min-h-11 rounded-full border border-border bg-surface px-4 py-2 text-sm text-text disabled:opacity-50"
        >
          {busy ? tActions("rejecting") : tActions("reject")}
        </button>
        {detail.status === "published" ? (
          <button
            type="button"
            disabled={busy || !canTakeDownCustomerClip(detail, reason)}
            onClick={() => void act("takedown")}
            data-testid="admin-customer-clip-takedown"
            className="tap min-h-11 rounded-full border border-danger bg-surface px-4 py-2 text-sm text-danger disabled:opacity-50"
          >
            {tActions("takedown")}
          </button>
        ) : null}
      </div>

      {error ? (
        <p role="alert" data-testid="admin-customer-clip-error" className="text-sm text-danger">
          {error}
        </p>
      ) : null}

      {outcome ? (
        <p role="status" data-testid="admin-customer-clip-outcome" className="text-sm text-success">
          {outcome === "published"
            ? tActions("approved")
            : outcome === "rejected"
              ? tActions("rejected")
              : tActions("takenDown")}
        </p>
      ) : null}

      {suspended ? (
        <p
          role="status"
          data-testid="admin-customer-clip-suspended"
          className="text-sm text-danger"
        >
          {tEscalation("suspended")}
        </p>
      ) : null}

      <p className="text-xs text-muted">{tEscalation("policy")}</p>
    </section>
  );
}
