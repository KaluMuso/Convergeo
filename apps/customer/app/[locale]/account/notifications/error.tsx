"use client";

import { EmptyState } from "@vergeo/ui/src/empty-state";
import { useTranslations } from "next-intl";

export default function NotificationsError({ reset }: { reset: () => void }) {
  const t = useTranslations("notifications.center");

  return (
    <div data-testid="notifications-error" className="mt-6 py-4" role="alert">
      <EmptyState
        title={t("loadError")}
        body={t("pageDescription")}
        action={
          <button
            type="button"
            className="inline-flex min-h-11 items-center justify-center rounded-lg border border-border px-5 text-sm font-semibold focus-visible:outline-none focus-visible:shadow-focusRing"
            onClick={reset}
          >
            {t("retry")}
          </button>
        }
      />
    </div>
  );
}
