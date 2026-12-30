"use client";

import { ErrorState } from "@vergeo/ui/src/error-state";
import { useRouter } from "next/navigation";

export type AccountListRefreshErrorLabels = {
  title: string;
  body?: string;
  retry: string;
};

/** Recoverable server-list failure — reloads the RSC payload without changing routes. */
export function AccountListRefreshError({
  labels,
  testId = "account-list-load-error",
}: {
  labels: AccountListRefreshErrorLabels;
  testId?: string;
}) {
  const router = useRouter();
  return (
    <ErrorState
      title={labels.title}
      body={labels.body}
      retryLabel={labels.retry}
      onRetry={() => router.refresh()}
      data-testid={testId}
      className="w-full rounded-xl border border-border bg-surface py-10"
    />
  );
}
