import type { ReactNode } from "react";

function mergeClasses(...classes: Array<string | false | undefined>): string {
  return classes.filter(Boolean).join(" ");
}

export type SkipToContentLinkProps = {
  href: string;
  children: ReactNode;
  className?: string;
};

/** Skip link ≥24×24 CSS px at rest (Lighthouse tap-target / QA1-003). */
export function SkipToContentLink({ href, children, className }: SkipToContentLinkProps) {
  return (
    <a
      href={href}
      className={mergeClasses(
        "absolute left-2 top-2 z-[100] flex min-h-6 min-w-6 -translate-y-[120vh] items-center rounded bg-primary px-3 text-sm font-medium text-[var(--primary-btn-fg)] focus:translate-y-0 focus:min-h-11 focus:px-4 focus:shadow-focusRing",
        className,
      )}
    >
      {children}
    </a>
  );
}
