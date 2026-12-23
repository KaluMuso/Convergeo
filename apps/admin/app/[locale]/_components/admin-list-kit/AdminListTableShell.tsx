"use client";

import type { ReactNode } from "react";

type AdminListTableShellProps = {
  children: ReactNode;
  className?: string;
  "data-testid"?: string;
  /** Required: the table is hidden below `md`, so every list needs a phone view. */
  mobile: ReactNode;
};

/**
 * Desktop table scroll region with sticky header (see apps/admin globals.css).
 * Pass card markup in `mobile` for small viewports.
 */
export function AdminListTableShell({
  children,
  className,
  "data-testid": dataTestId,
  mobile,
}: AdminListTableShellProps) {
  return (
    <>
      <div className="md:hidden">{mobile}</div>
      <div
        className={`hidden overflow-x-auto rounded-lg border border-border bg-surface md:block ${className ?? ""}`}
        data-testid={dataTestId}
      >
        {children}
      </div>
    </>
  );
}
