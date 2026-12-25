"use client";

import Link from "next/link";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";

import { AdminLoadFailure } from "../../_components/AdminLoadFailure";
import { resolveQueueLoadFailure } from "../../_components/queue-load-failure";
import { LoadingBlock } from "../../_components/StateBlocks";

const backLinkClass =
  "inline-flex min-h-11 items-center text-sm font-medium text-primary underline-offset-2 hover:underline focus-visible:outline-none focus-visible:shadow-focusRing rounded-sm";

import { type DisputeDetail, disputesApi } from "./api";
import { ContextPanel } from "./ContextPanel";
import { DecisionPanel } from "./DecisionPanel";
import { DisputeSlaBadge } from "./DisputeSlaBadge";
import { EvidenceViewer } from "./EvidenceViewer";

type DisputeReviewDetailProps = {
  locale: string;
  disputeId: string;
};

export function DisputeReviewDetail({ locale, disputeId }: DisputeReviewDetailProps) {
  const t = useTranslations("admin.disputes.detail");
  const [detail, setDetail] = useState<DisputeDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [permissionDenied, setPermissionDenied] = useState(false);

  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(
    async (silent = false) => {
      // A silent reload keeps the current detail mounted (no loading flash), so
      // a notice set by an action stays visible.
      if (!silent) setLoading(true);
      setError(null);
      setPermissionDenied(false);
      try {
        const data = await disputesApi.request<DisputeDetail>(`/admin/disputes/${disputeId}`);
        setDetail(data);
      } catch (err) {
        const failure = resolveQueueLoadFailure(err);
        setPermissionDenied(failure.permissionDenied);
        setError(t(failure.messageKey));
        setDetail(null);
      } finally {
        setLoading(false);
      }
    },
    [disputeId, t],
  );

  useEffect(() => {
    void load();
  }, [load]);

  if (loading) {
    return <LoadingBlock label={t("loading")} rows={4} />;
  }

  if (error || !detail) {
    return (
      <AdminLoadFailure
        permissionDenied={permissionDenied}
        message={error ?? t("error")}
        hint={permissionDenied ? t("permissionDeniedHint") : undefined}
        retryLabel={t("retry")}
        onRetry={() => void load()}
      />
    );
  }

  return (
    <div className="min-w-0 space-y-6 overflow-x-hidden" data-testid="dispute-review-detail">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Link className={backLinkClass} href={`/${locale}/disputes`}>
          {t("back")}
        </Link>
        <DisputeSlaBadge badge={detail.sla_badge} />
      </div>

      <header className="space-y-1">
        <h1 className="font-display text-xl text-text">{t("title")}</h1>
        <p className="text-sm text-text-2">
          {t("summary", {
            orderId: detail.order_id,
            status: detail.status,
            vendor: detail.order.vendor_display_name,
          })}
        </p>
      </header>

      <section
        className="space-y-2 rounded-md border border-border p-4"
        data-testid="dispute-customer-statement"
      >
        <h2 className="text-sm font-semibold text-text">{t("customerStatement")}</h2>
        <p className="whitespace-pre-line break-words text-sm text-text">
          {detail.customer_statement ?? t("customerStatementEmpty")}
        </p>
      </section>

      {detail.vendor_response ? (
        <section className="space-y-2 rounded-md border border-border p-4">
          <h2 className="text-sm font-semibold text-text">{t("vendorResponse")}</h2>
          <p className="text-sm text-text">{detail.vendor_response}</p>
        </section>
      ) : null}

      <section className="space-y-3">
        <h2 className="text-sm font-semibold text-text">{t("evidenceTitle")}</h2>
        <EvidenceViewer evidence={detail.evidence} evidenceAvailable={detail.evidence_available} />
      </section>

      <section className="space-y-3 rounded-md border border-border p-4">
        <h2 className="text-sm font-semibold text-text">{t("contextTitle")}</h2>
        <ContextPanel locale={locale} order={detail.order} />
      </section>

      {notice ? (
        <p role="status" className="text-sm text-success">
          {notice}
        </p>
      ) : null}
      <DecisionPanel
        detail={detail}
        onDecided={(outcome) => {
          setNotice(outcome === "escalated" ? t("decision.escalateSuccess") : null);
          void load(true);
        }}
      />
    </div>
  );
}
