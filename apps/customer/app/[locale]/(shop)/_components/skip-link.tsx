/**
 * The page's "Skip to content" link. It must come before every other control, including the
 * utility strip above the header, so that it is the first thing Tab reaches (#1360).
 */
export function SkipLink({ mainId, label }: { mainId: string; label: string }) {
  return (
    <a
      href={`#${mainId}`}
      className="fixed left-2 top-2 z-[100] flex min-h-6 min-w-6 -translate-y-[120vh] items-center rounded bg-primary px-3 text-sm font-medium text-[var(--primary-btn-fg)] focus:translate-y-0 focus:min-h-11 focus:px-4 focus:shadow-focusRing"
    >
      {label}
    </a>
  );
}
