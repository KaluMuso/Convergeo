import type { StatusTone } from "./status-chip";

/** Admin SLA queue vocabulary → StatusChip tone (KYC + disputes). */
const SLA_BADGE_TONE: Record<string, StatusTone> = {
  on_track: "success",
  due_soon: "warning",
  overdue: "danger",
};

/**
 * Maps an SLA badge id to a StatusChip tone. Unknown or empty values degrade to
 * neutral so new API values never crash the queue UI.
 */
export function slaTone(badge: string): StatusTone {
  return SLA_BADGE_TONE[badge] ?? "neutral";
}
