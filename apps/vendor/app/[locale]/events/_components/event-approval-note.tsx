import { useTranslations } from "next-intl";

import type { EventApproval, EventStatus } from "../_lib/events-client";

type EventApprovalNoteProps = {
  status: EventStatus;
  approval: EventApproval | null;
  reason: string | null;
  approvalRequired: boolean;
};

/** Tells the organiser what happens next: waiting, sent back, or what puts it back in the queue. */
export function EventApprovalNote({
  status,
  approval,
  reason,
  approvalRequired,
}: EventApprovalNoteProps) {
  const t = useTranslations("vendor.events.approval");
  if (!approvalRequired || (status !== "draft" && status !== "published")) {
    return null;
  }
  if (status === "draft" && approval === "changes_requested") {
    return (
      <div className="space-y-1 rounded-md bg-warning/10 px-3 py-2 text-sm text-text" role="status">
        <p className="font-semibold">{t("sentBackTitle")}</p>
        {reason ? <p className="whitespace-pre-line break-words">{reason}</p> : null}
        <p className="text-text-2">{t("sentBackNext")}</p>
      </div>
    );
  }
  const key = status === "published" ? "liveHint" : approval === "pending" ? "waiting" : "hint";
  return (
    <p className="rounded-md bg-bg-2 px-3 py-2 text-sm text-text-2" role="status">
      {t(key)}
    </p>
  );
}
