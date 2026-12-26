"use client";

import { ApiError } from "@vergeo/config";
import { FormField } from "@vergeo/ui/src/form-field";
import { Textarea } from "@vergeo/ui/src/textarea";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";

import { AdminLoadFailure } from "../../../_components/AdminLoadFailure";
import { ConfirmModal } from "../../../_components/ConfirmModal";
import { resolveQueueLoadFailure } from "../../../_components/queue-load-failure";
import { EmptyBlock, LoadingBlock } from "../../../_components/StateBlocks";
import {
  approveEvent,
  listEventApprovals,
  sendEventBack,
  type EventApproval,
} from "../../_components/api";

import { EventApprovalCard } from "./EventApprovalCard";

const MIN_REASON = 3;
const MAX_REASON = 1000;

const ERROR_KEYS: Record<string, string> = {
  event_changed_since_review: "changed",
  not_found: "changed",
  past_instance: "past",
  event_dates_over: "over",
  event_high_value_verification_required: "highValue",
  private_event_access_code_required: "accessCode",
  organiser_dispute_suspended: "organiser",
  kyc_required: "organiser",
};

function errorKey(error: unknown): string {
  if (!(error instanceof ApiError)) return "failed";
  return ERROR_KEYS[error.code] ?? (error.status === 403 ? "permission" : "failed");
}

type Decision = { event: EventApproval; action: "approve" | "sendBack" };

export function EventApprovalQueue() {
  const t = useTranslations("admin.events.approvals");
  const [items, setItems] = useState<EventApproval[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [failure, setFailure] = useState<{ permissionDenied: boolean } | null>(null);
  const [decision, setDecision] = useState<Decision | null>(null);
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    setFailure(null);
    try {
      const queue = await listEventApprovals();
      setItems(queue.items);
      setTotal(queue.total);
    } catch (err) {
      setFailure(resolveQueueLoadFailure(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const open = (event: EventApproval, action: Decision["action"]) => {
    setReason("");
    setError(null);
    setNotice(null);
    setDecision({ event, action });
  };

  const decide = async (): Promise<boolean> => {
    if (!decision) return false;
    const { event, action } = decision;
    setError(null);
    try {
      await (action === "approve" ? approveEvent(event) : sendEventBack(event, reason.trim()));
    } catch (err) {
      const key = errorKey(err);
      if (key !== "changed") {
        setError(t(`errors.${key}`));
        return false;
      }
      // What was on screen is out of date: show the new version before any decision.
      setNotice(t("errors.changed"));
      await load();
      return true;
    }
    setNotice(t(action === "approve" ? "approved" : "sentBack", { title: event.title }));
    await load();
    return true;
  };

  if (loading) return <LoadingBlock label={t("loading")} />;
  if (failure) {
    return (
      <AdminLoadFailure
        permissionDenied={failure.permissionDenied}
        message={t(failure.permissionDenied ? "errors.permission" : "errors.load")}
        retryLabel={t("retry")}
        onRetry={() => void load()}
      />
    );
  }

  const length = reason.trim().length;
  return (
    <div className="space-y-4">
      <p role="status" className="text-sm text-text-2">
        {notice}
      </p>
      {items.length === 0 ? (
        <EmptyBlock title={t("empty")} body={t("emptyBody")} />
      ) : (
        <>
          <p className="text-sm text-muted">
            {total > items.length
              ? t("showing", { shown: items.length, total })
              : t("waiting", { count: total })}
          </p>
          <ul className="list-none space-y-4 p-0">
            {items.map((event) => (
              <li key={event.event_id}>
                <EventApprovalCard
                  event={event}
                  onApprove={() => open(event, "approve")}
                  onSendBack={() => open(event, "sendBack")}
                />
              </li>
            ))}
          </ul>
        </>
      )}
      {decision ? (
        <ConfirmModal
          open
          title={t(`${decision.action}.title`)}
          summary={t(`${decision.action}.summary`, { title: decision.event.title })}
          confirmLabel={t(`${decision.action}.confirm`)}
          canConfirm={
            decision.action === "approve" || (length >= MIN_REASON && length <= MAX_REASON)
          }
          onConfirm={decide}
          onClose={() => setDecision(null)}
          error={error}
          data-testid="event-approval-confirm"
        >
          {decision.action === "sendBack" ? (
            <FormField label={t("sendBack.reason")} helpText={t("sendBack.reasonHelp")} required>
              <Textarea
                value={reason}
                maxLength={MAX_REASON}
                onChange={(change) => setReason(change.target.value)}
              />
            </FormField>
          ) : null}
        </ConfirmModal>
      ) : null}
    </div>
  );
}
