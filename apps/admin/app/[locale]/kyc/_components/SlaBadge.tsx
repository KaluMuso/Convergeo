"use client";

import { slaTone } from "@vergeo/ui/src/sla-tone";
import { StatusChip } from "@vergeo/ui/src/status-chip";
import { useTranslations } from "next-intl";

import type { SlaBadge as SlaBadgeValue } from "./api";

type SlaBadgeProps = {
  badge: SlaBadgeValue | string;
};

const KNOWN_BADGES = new Set<SlaBadgeValue>(["on_track", "due_soon", "overdue"]);

export function SlaBadge({ badge }: SlaBadgeProps) {
  const t = useTranslations("admin.kyc.queue.sla");
  const label = KNOWN_BADGES.has(badge as SlaBadgeValue) ? t(badge as SlaBadgeValue) : t("unknown");
  return <StatusChip tone={slaTone(badge)} label={label} />;
}
