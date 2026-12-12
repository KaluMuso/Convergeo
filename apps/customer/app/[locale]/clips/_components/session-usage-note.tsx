"use client";

import { useTranslations } from "next-intl";

import { formatBytes } from "./size";

/**
 * "About 12 MB used in this session" beside the data-saver switch (P9).
 * Renders nothing until a clip with a known size has played.
 */
export function SessionUsageNote({ bytes }: { bytes: number }) {
  const t = useTranslations("clips");
  const size = formatBytes(bytes);

  if (!size) {
    return null;
  }

  const formatted =
    size.unit === "MB"
      ? t("size.megabytes", { value: size.value })
      : t("size.kilobytes", { value: size.value });

  return (
    <p data-testid="clips-session-usage" className="text-xs text-muted">
      {t("cost.sessionUsage", { size: formatted })}
    </p>
  );
}
