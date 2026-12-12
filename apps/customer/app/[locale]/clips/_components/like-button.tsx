"use client";

import { useTranslations } from "next-intl";

/**
 * The heart on a clip. Presentational: the card owns the like state through
 * `useClipLike`, so a future double-tap and this button never disagree.
 */
export function ClipLikeButton({
  liked,
  count,
  onToggle,
}: {
  liked: boolean;
  count: number;
  onToggle: () => void;
}) {
  const t = useTranslations("clips");

  return (
    <button
      type="button"
      aria-pressed={liked}
      aria-label={liked ? t("engagement.unlike") : t("engagement.like")}
      data-testid="clip-like-button"
      onClick={onToggle}
      className="tap inline-flex min-h-11 items-center gap-1 rounded-full bg-surface/80 px-3 py-2 text-xs text-text focus-visible:outline-none focus-visible:shadow-focusRing"
    >
      <svg
        xmlns="http://www.w3.org/2000/svg"
        viewBox="0 0 24 24"
        className={`h-4 w-4 ${liked ? "fill-danger text-danger" : "fill-none"}`}
        stroke="currentColor"
        strokeWidth={2}
        aria-hidden
      >
        <path d="M12 21s-7.5-4.6-9.6-9.1C1 8.6 3 5 6.6 5c2.1 0 3.6 1.2 4.4 2.5C11.8 6.2 13.3 5 15.4 5 19 5 21 8.6 19.6 11.9 17.5 16.4 12 21 12 21z" />
      </svg>
      <span data-testid="clip-like-count">{t("feed.likeCount", { count })}</span>
    </button>
  );
}
