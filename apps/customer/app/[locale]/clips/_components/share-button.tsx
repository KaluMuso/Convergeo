"use client";

import { useLocale, useTranslations } from "next-intl";
import { useEffect, useState } from "react";

/**
 * Share a clip from the feed, the way Reels, Shorts and WeChat Channels let a
 * viewer pass a video on in one tap.
 *
 * The link points at the per-clip page (M17-P08), which is already server-
 * rendered with Open Graph tags and stays poster-first, so a shared link costs
 * the person who opens it nothing until they tap play.
 *
 * Sharing moves no video bytes. On phones the system share sheet opens (WhatsApp,
 * Facebook and SMS live there); where there is none, the link is copied instead.
 */

type ShareState = "idle" | "copied" | "failed";

/** How long the "Link copied" / failure note stays before it clears. */
const NOTE_MS = 2500;

export function clipShareUrl(origin: string, locale: string, clipId: string): string {
  return `${origin}/${locale}/clips/${encodeURIComponent(clipId)}`;
}

function isAbort(error: unknown): boolean {
  // Closing the share sheet rejects with AbortError. That is a choice, not a failure.
  return (
    typeof error === "object" &&
    error !== null &&
    "name" in error &&
    (error as { name?: unknown }).name === "AbortError"
  );
}

export function ClipShareButton({ clipId, vendorName }: { clipId: string; vendorName: string }) {
  const t = useTranslations("clips");
  const locale = useLocale();
  const [state, setState] = useState<ShareState>("idle");

  useEffect(() => {
    if (state === "idle") {
      return;
    }
    const timer = window.setTimeout(() => setState("idle"), NOTE_MS);
    return () => window.clearTimeout(timer);
  }, [state]);

  const onShare = async () => {
    const url = clipShareUrl(window.location.origin, locale, clipId);
    const title = t("share.title", { vendor: vendorName });
    try {
      if (typeof navigator.share === "function") {
        await navigator.share({ title, url });
        return;
      }
      await navigator.clipboard.writeText(url);
      setState("copied");
    } catch (error) {
      if (isAbort(error)) {
        return;
      }
      setState("failed");
    }
  };

  return (
    <span className="inline-flex items-center gap-2">
      <button
        type="button"
        data-testid="clip-share-button"
        onClick={() => void onShare()}
        className="tap inline-flex min-h-11 items-center gap-2 rounded-full bg-surface/90 px-4 py-2 text-sm font-medium text-text focus-visible:outline-none focus-visible:shadow-focusRing"
      >
        <svg
          xmlns="http://www.w3.org/2000/svg"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
          className="h-5 w-5"
          aria-hidden
        >
          <circle cx="18" cy="5" r="3" />
          <circle cx="6" cy="12" r="3" />
          <circle cx="18" cy="19" r="3" />
          <path d="M8.6 13.5l6.8 4M15.4 6.5l-6.8 4" />
        </svg>
        <span>{t("share.action")}</span>
      </button>
      <span role="status" data-testid="clip-share-status" className="text-xs text-text">
        {state === "copied" ? t("share.copied") : state === "failed" ? t("share.failed") : ""}
      </span>
    </span>
  );
}
