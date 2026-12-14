"use client";

import { EmptyState } from "@vergeo/ui/src/empty-state";
import { ErrorState } from "@vergeo/ui/src/error-state";
import { useTranslations } from "next-intl";

export function CustomerClipsSkeleton() {
  const t = useTranslations("customerClips");
  return (
    <p
      role="status"
      data-testid="customer-clips-skeleton"
      className="mx-auto max-w-md px-4 py-16 text-center text-sm text-muted"
    >
      {t("feed.loading")}
    </p>
  );
}

export function CustomerClipsEmpty() {
  const t = useTranslations("customerClips");
  return (
    <EmptyState
      illustration="empty-cart"
      title={t("feed.empty.title")}
      body={t("feed.empty.body")}
      data-testid="customer-clips-empty"
    />
  );
}

export function CustomerClipsFeedError({ onRetry }: { onRetry?: () => void }) {
  const t = useTranslations("customerClips");
  return (
    <ErrorState
      title={t("feed.error.title")}
      retryLabel={onRetry ? t("feed.error.retry") : undefined}
      onRetry={onRetry}
      data-testid="customer-clips-error"
    />
  );
}
