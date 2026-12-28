"use client";

import { ApiError } from "@vergeo/config";
import { formatK } from "@vergeo/i18n";
import { useTranslations } from "next-intl";
import { useState } from "react";

import { adminErrorMessage } from "../../../../lib/admin-error";
import { kwachaToNgwee } from "../../../../lib/kwacha-input";
import { payoutsEnabled } from "../../../../lib/payout-posture";
import { ConfirmModal } from "../../_components/ConfirmModal";

import { type AdminDecisionType, type DisputeDetail, disputesApi } from "./api";

type DecisionPanelProps = {
  detail: DisputeDetail;
  onDecided: (outcome?: "escalated") => void;
};

/** Server error: refunds are refused while payouts are disabled (no money moved). */
const REFUND_UNAVAILABLE_PAYOUTS_DISABLED = "dispute.refund_unavailable_payouts_disabled";

/** Server errors: refunds go only to the verified paying number (#1194). */
const REFUND_DESTINATION_UNVERIFIED = "refund.destination_unverified";
const REFUND_DESTINATION_MISMATCH = "refund.destination_mismatch";

export function DecisionPanel({ detail, onDecided }: DecisionPanelProps) {
  const t = useTranslations("admin.disputes.detail.decision");
  const te = useTranslations("admin.requestErrors");
  const payoutsOn = payoutsEnabled();
  // No default outcome: the admin must choose one explicitly (a pre-selected full
  // refund or release is one mis-click away from moving the wrong money).
  const [decision, setDecision] = useState<AdminDecisionType | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [note, setNote] = useState("");
  const [escalateNote, setEscalateNote] = useState("");
  const [partialKwacha, setPartialKwacha] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  if (!detail.decidable) {
    return (
      <section className="rounded-md border border-border p-4">
        <h2 className="text-sm font-semibold text-text">{t("title")}</h2>
        <p className="mt-2 text-sm text-muted">{t("alreadyResolved")}</p>
        {detail.admin_decision ? (
          <p className="mt-2 text-sm text-text">{detail.admin_decision}</p>
        ) : null}
      </section>
    );
  }

  // The backend only accepts a decision from under_review (409 otherwise), so an
  // open / vendor_responded dispute must be escalated to review first.
  const needsEscalation = detail.status !== "under_review";

  const escalate = async () => {
    if (!escalateNote.trim()) {
      setError(t("escalateNoteRequired"));
      return;
    }
    setSubmitting(true);
    setError(null);
    setMessage(null);
    try {
      await disputesApi.request(`/disputes/${detail.id}/escalate`, {
        method: "POST",
        body: JSON.stringify({ note: escalateNote.trim() }),
      });
      setEscalateNote("");
      // The parent reloads in place and shows the "moved to review" notice.
      onDecided("escalated");
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        // Another admin already moved it: reload so the panel matches the server.
        onDecided();
        return;
      }
      setError(t("escalateFailure"));
    } finally {
      setSubmitting(false);
    }
  };

  if (needsEscalation) {
    return (
      <section
        className="space-y-3 rounded-md border border-border p-4"
        data-testid="dispute-escalate"
      >
        <h2 className="text-sm font-semibold text-text">{t("title")}</h2>
        <p className="text-sm text-muted">{t("escalateIntro")}</p>
        <label className="block space-y-1 text-sm">
          <span>{t("escalateNote")}</span>
          <textarea
            className="min-h-24 w-full rounded-md border border-border p-2"
            maxLength={2000}
            value={escalateNote}
            onChange={(event) => setEscalateNote(event.target.value)}
          />
        </label>
        <button
          type="button"
          disabled={submitting}
          className="inline-flex min-h-11 items-center rounded-md bg-primary px-4 text-sm font-medium text-[var(--primary-btn-fg)] disabled:opacity-60"
          onClick={() => void escalate()}
        >
          {t("escalate")}
        </button>
        {message ? (
          <p role="status" className="text-sm text-success">
            {message}
          </p>
        ) : null}
        {error ? (
          <p role="alert" className="text-sm text-danger">
            {error}
          </p>
        ) : null}
      </section>
    );
  }

  const submit = () => {
    if (decision === null) {
      setError(t("decisionRequired"));
      return;
    }
    if (!note.trim()) {
      setError(t("noteRequired"));
      return;
    }

    const partialValue =
      decision === "partial_refund" ? (kwachaToNgwee(partialKwacha) ?? undefined) : undefined;
    if (decision === "partial_refund") {
      if (!partialValue) {
        setError(t("partialRequired"));
        return;
      }
      if (partialValue > detail.order.order_total_ngwee) {
        setError(t("partialTooHigh", { max: formatK(detail.order.order_total_ngwee) }));
        return;
      }
    }

    setError(null);
    setConfirming(true);
  };

  const execute = async (): Promise<boolean> => {
    // Defence in depth: refund outcomes are never sent while payouts are off,
    // even if the disabled radios were bypassed.
    if (decision === null || (!payoutsOn && decision !== "release")) {
      setError(decision === null ? t("decisionRequired") : t("payoutsOffTitle"));
      return false;
    }
    const partialValue =
      decision === "partial_refund" ? (kwachaToNgwee(partialKwacha) ?? undefined) : undefined;
    if (decision === "partial_refund" && !partialValue) {
      setError(t("partialRequired"));
      return false;
    }
    setSubmitting(true);
    setError(null);
    setMessage(null);
    try {
      await disputesApi.request(`/admin/disputes/${detail.id}/decide`, {
        method: "POST",
        body: JSON.stringify({
          decision,
          note: note.trim(),
          partial_refund_ngwee: partialValue ?? null,
        }),
      });
      setMessage(t("success"));
      onDecided();
      return true;
    } catch (err) {
      setError(
        err instanceof ApiError && err.code === REFUND_UNAVAILABLE_PAYOUTS_DISABLED
          ? t("refundUnavailablePayoutsDisabled")
          : err instanceof ApiError && err.code === REFUND_DESTINATION_UNVERIFIED
            ? t("destinationUnverified")
            : err instanceof ApiError && err.code === REFUND_DESTINATION_MISMATCH
              ? t("destinationMismatch")
              : adminErrorMessage(err, te, t("failure")),
      );
      return false;
    } finally {
      setSubmitting(false);
    }
  };

  const refundNgwee =
    decision === "full_refund"
      ? detail.order.order_total_ngwee
      : decision === "partial_refund"
        ? (kwachaToNgwee(partialKwacha) ?? 0)
        : 0;

  return (
    <section
      className="space-y-4 rounded-md border border-border p-4"
      data-testid="dispute-decision-form"
    >
      <h2 className="text-sm font-semibold text-text">{t("title")}</h2>
      <p className="text-sm text-muted">{t("subtitle")}</p>

      {!payoutsOn ? (
        <div
          role="note"
          data-testid="payouts-disabled-note"
          className="space-y-1 rounded-md border border-warning/40 bg-warning/5 p-3 text-sm"
        >
          <p className="font-medium text-text">{t("payoutsOffTitle")}</p>
          <p className="text-muted">{t("payoutsOffBody")}</p>
        </div>
      ) : null}

      <fieldset className="space-y-2">
        <legend className="text-sm font-medium text-text">{t("outcome")}</legend>
        <label className="flex min-h-11 items-center gap-2 text-sm">
          <input
            checked={decision === "full_refund"}
            disabled={!payoutsOn}
            name="decision"
            type="radio"
            value="full_refund"
            onChange={() => setDecision("full_refund")}
          />
          {t("fullRefund")}
        </label>
        <label className="flex min-h-11 items-center gap-2 text-sm">
          <input
            checked={decision === "partial_refund"}
            disabled={!payoutsOn}
            name="decision"
            type="radio"
            value="partial_refund"
            onChange={() => setDecision("partial_refund")}
          />
          {t("partialRefund")}
        </label>
        <label className="flex min-h-11 items-center gap-2 text-sm">
          <input
            checked={decision === "release"}
            name="decision"
            type="radio"
            value="release"
            onChange={() => setDecision("release")}
          />
          {t("release")}
        </label>
      </fieldset>

      {decision === "partial_refund" ? (
        <label className="block space-y-1 text-sm">
          <span>
            {t("partialAmount", {
              max: formatK(detail.order.order_total_ngwee),
            })}
          </span>
          {refundNgwee > 0 ? (
            <span className="block font-mono text-xs text-muted">
              {t("amountPreview", { amount: formatK(refundNgwee) })}
            </span>
          ) : null}
          <input
            className="min-h-11 w-full rounded-md border border-border px-2 font-mono"
            inputMode="decimal"
            type="text"
            autoComplete="off"
            data-testid="partial-kwacha"
            value={partialKwacha}
            onChange={(event) => setPartialKwacha(event.target.value)}
          />
        </label>
      ) : null}

      {decision !== null && decision !== "release" ? (
        <p className="text-sm text-muted" data-testid="refund-destination-note">
          {t("refundToPayer")}
        </p>
      ) : null}

      <label className="block space-y-1 text-sm">
        <span>{t("note")}</span>
        <textarea
          className="min-h-24 w-full rounded-md border border-border p-2"
          value={note}
          onChange={(event) => setNote(event.target.value)}
        />
      </label>

      <button
        type="button"
        disabled={submitting || decision === null}
        className="inline-flex min-h-11 items-center rounded-md bg-primary px-4 text-sm font-medium text-[var(--primary-btn-fg)] disabled:opacity-60"
        onClick={submit}
      >
        {t("review")}
      </button>

      {message ? (
        <p role="status" className="text-sm text-success">
          {message}
        </p>
      ) : null}
      {error && !confirming ? (
        <p role="alert" className="text-sm text-danger">
          {error}
        </p>
      ) : null}

      <ConfirmModal
        open={confirming}
        title={t("confirmTitle")}
        destructive={decision !== null && decision !== "release"}
        confirmLabel={t("submit")}
        onConfirm={execute}
        onClose={() => {
          setConfirming(false);
          setError(null);
        }}
        error={error}
        data-testid="dispute-confirm"
        summary={
          <div className="space-y-2">
            <p>
              {decision
                ? t(`confirmSummary.${decision}`, {
                    amount: formatK(refundNgwee),
                  })
                : null}
            </p>
            {decision !== null && decision !== "release" ? (
              <p className="font-mono text-xs">{t("refundToPayer")}</p>
            ) : null}
            <p className="text-xs text-muted">{t("noteRecorded")}</p>
          </div>
        }
      />
    </section>
  );
}
