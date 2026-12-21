"use client";

import Link from "next/link";

import { useAdminPermissions } from "../../../lib/roles-api";

export type AdminBoardLink = {
  href: string;
  label: string;
  /** Show the link when the operator holds any of these permissions (or is unrestricted). */
  anyOf: string[];
};

/** Permission-aware links from an existing page to the read-only boards. */
export function AdminBoardLinks({ links }: { links: AdminBoardLink[] }) {
  const grants = useAdminPermissions();
  if (grants === null) return null;
  const visible = links.filter(
    (link) => grants.unrestricted || link.anyOf.some((p) => grants.permissions.includes(p)),
  );
  if (visible.length === 0) return null;
  return (
    <nav className="flex flex-wrap gap-2" data-testid="admin-board-links">
      {visible.map((link) => (
        <Link
          key={link.href}
          href={link.href}
          className="inline-flex min-h-11 items-center rounded-md border border-border bg-surface px-3 text-sm font-medium text-primary press-scale hover:border-primary"
        >
          {link.label}
        </Link>
      ))}
    </nav>
  );
}
