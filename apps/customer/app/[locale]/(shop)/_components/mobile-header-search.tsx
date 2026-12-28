"use client";

import { BottomSheet } from "@vergeo/ui/src/bottom-sheet";
import { IconSearch } from "@vergeo/ui/src/icons";
import { usePathname } from "next/navigation";
import { useState } from "react";

import { SearchInput, type SearchInputLabels } from "./search/search-input";

/** In-page search on `/{locale}/search` — hide header affordance to avoid duplicates. */
export function isLocaleSearchPath(pathname: string | null): boolean {
  if (!pathname) return false;
  const segments = pathname.split("/").filter(Boolean);
  return segments.at(-1) === "search";
}

type MobileHeaderSearchProps = {
  locale: string;
  labels: SearchInputLabels;
  sheetTitle: string;
  triggerLabel: string;
  askLabel?: string;
};

/**
 * Mobile/tablet header search affordance — opens a bottom sheet with the
 * shared SearchInput (suggestions, recent-on-focus, deep-links).
 */
export function MobileHeaderSearch({
  locale,
  labels,
  sheetTitle,
  triggerLabel,
  askLabel,
}: MobileHeaderSearchProps) {
  const pathname = usePathname();
  const [open, setOpen] = useState(false);

  if (isLocaleSearchPath(pathname)) {
    return null;
  }

  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="flex h-11 w-full items-center gap-2 rounded-pill border-2 border-primary bg-surface px-4 text-sm text-text-2 shadow-1 transition-colors hover:border-primary-deep focus-visible:outline-none focus-visible:shadow-focusRing"
        aria-label={triggerLabel}
        data-testid="mobile-header-search-trigger"
      >
        <IconSearch className="text-primary" aria-hidden />
        <span className="truncate">{labels.placeholder}</span>
      </button>

      <BottomSheet
        open={open}
        onClose={() => setOpen(false)}
        title={sheetTitle}
        snapHeight="auto"
        data-testid="mobile-header-search-sheet"
      >
        <div className="px-4 pb-6 pt-2">
          {/* No `autoFocus` here: the sheet's focus trap already moves focus to
              the first control (this input) on open. An input that focuses
              itself on mount wins the race for `document.activeElement`, so the
              trap records it — not the trigger — as the element to restore to,
              and dismissing the sheet drops focus to <body>. */}
          <SearchInput locale={locale} labels={labels} askLabel={askLabel} />
        </div>
      </BottomSheet>
    </>
  );
}
