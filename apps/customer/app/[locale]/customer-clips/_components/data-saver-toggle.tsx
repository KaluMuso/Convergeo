"use client";

import { useTranslations } from "next-intl";

export function CustomerDataSaverToggle({
  on,
  onChange,
}: {
  on: boolean;
  onChange: (next: boolean) => void;
}) {
  const t = useTranslations("customerClips");

  return (
    <button
      type="button"
      role="switch"
      aria-checked={on}
      aria-label={on ? t("feed.dataSaverOn") : t("feed.dataSaverOff")}
      data-testid="customer-clips-data-saver"
      onClick={() => onChange(!on)}
      className="tap inline-flex min-h-11 items-center gap-2 rounded-full border border-border bg-surface px-3 py-2 text-sm text-text focus-visible:outline-none focus-visible:shadow-focusRing"
    >
      <span
        aria-hidden
        className={`inline-block h-3 w-3 rounded-full ${on ? "bg-success" : "bg-muted"}`}
      />
      <span>
        {t("feed.dataSaver")}: {on ? t("feed.dataSaverOn") : t("feed.dataSaverOff")}
      </span>
    </button>
  );
}
