"use client";

import { Skeleton } from "@vergeo/ui/src/skeleton";

type AdminListLoadingProps = {
  label: string;
  testId?: string;
  rows?: number;
};

export function AdminListLoading({
  label,
  testId = "admin-list-loading",
  rows = 4,
}: AdminListLoadingProps) {
  return (
    <div className="space-y-3" data-testid={testId} role="status" aria-busy="true">
      <p className="sr-only">{label}</p>
      {Array.from({ length: rows }, (_, index) => (
        <Skeleton key={index} height="4rem" />
      ))}
    </div>
  );
}
