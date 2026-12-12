"use client";

import { slaTone } from "@vergeo/ui/src/sla-tone";
import { StatusChip } from "@vergeo/ui/src/status-chip";
import { useTranslations } from "next-intl";

import type { SlaBadge } from "./api";

type DisputeSlaBadgeProps = {
  badge: SlaBadge | string;
};

const KNOWN_BADGES = new Set<SlaBadge>(["on_track", "due_soon", "overdue"]);

export function DisputeSlaBadge({ badge }: DisputeSlaBadgeProps) {
  const t = useTranslations("admin.disputes.queue.sla");
  const label = KNOWN_BADGES.has(badge as SlaBadge) ? t(badge as SlaBadge) : t("unknown");
  return <StatusChip tone={slaTone(badge)} label={label} />;
}
