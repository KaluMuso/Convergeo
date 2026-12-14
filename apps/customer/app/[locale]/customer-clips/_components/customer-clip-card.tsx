"use client";

import { glassClass } from "@vergeo/ui/src/glass";
import Image from "next/image";
import { useTranslations } from "next-intl";
import { useMemo, useState, type ReactNode } from "react";

import {
  connectionKind,
  preferredRendition,
  preloadMode,
  readStoredDataSaver,
} from "../../clips/_components/playback-policy";

import { ReportClipDialog } from "./report-clip-dialog";

import type { CustomerClipPublic } from "../../../../lib/customer-clips/types";

function pickVideoUrl(clip: CustomerClipPublic, renditionKey: string): string | null {
  const direct = clip.renditions[renditionKey]?.url;
  if (direct) return direct;
  const fallback = clip.renditions["480p"]?.url ?? clip.renditions["720p"]?.url;
  return fallback ?? null;
}

export function CustomerClipCard({ clip }: { clip: CustomerClipPublic }) {
  const t = useTranslations("customerClips");
  const [playing, setPlaying] = useState(false);
  const [reportOpen, setReportOpen] = useState(false);

  const videoUrl = useMemo(() => {
    if (typeof window === "undefined") return null;
    const saver = readStoredDataSaver(window.localStorage);
    const connection = connectionKind(navigator as Parameters<typeof connectionKind>[0]);
    const rendition = preferredRendition(saver, connection);
    return pickVideoUrl(clip, rendition);
  }, [clip]);

  const preload = useMemo(() => {
    if (typeof window === "undefined") return "none" as const;
    const saver = readStoredDataSaver(window.localStorage);
    const connection = connectionKind(navigator as Parameters<typeof connectionKind>[0]);
    return preloadMode(saver, connection);
  }, []);

  return (
    <article
      data-testid="customer-clip-card"
      data-clip-id={clip.id}
      className="relative overflow-hidden rounded-2xl border border-border bg-surface"
    >
      <div className="relative aspect-[9/16] max-h-[70vh] w-full bg-bg-2">
        {playing && videoUrl ? (
          <video
            data-testid="customer-clip-video"
            className="h-full w-full object-contain"
            src={videoUrl}
            poster={clip.poster_url ?? undefined}
            controls
            playsInline
            preload={preload}
            // No autoplay — visitor tapped play explicitly (data-frugal on 3G).
          />
        ) : clip.poster_url ? (
          <Image
            src={clip.poster_url}
            alt=""
            fill
            sizes="(max-width: 360px) 100vw, 400px"
            className="object-cover"
            loading="lazy"
          />
        ) : (
          <div className="flex h-full items-center justify-center text-sm text-muted">
            {t("feed.brandMark")}
          </div>
        )}

        {!playing ? (
          <button
            type="button"
            data-testid="customer-clip-play"
            onClick={() => setPlaying(true)}
            className="tap absolute inset-0 flex items-center justify-center bg-black/20 text-sm font-medium text-surface motion-safe:transition-opacity"
          >
            <span className={`rounded-full px-4 py-2 ${glassClass("strip")}`}>
              {t("feed.play")}
            </span>
          </button>
        ) : null}

        <MotionSafeOverlay>
          <button
            type="button"
            data-testid="customer-clip-report"
            onClick={() => setReportOpen(true)}
            className={`tap absolute right-3 top-3 min-h-11 rounded-full px-3 py-2 text-xs font-medium text-text ${glassClass("bar")}`}
          >
            {t("feed.report")}
          </button>
        </MotionSafeOverlay>
      </div>

      {clip.caption ? (
        <p className="border-t border-border px-3 py-2 text-sm text-text">{clip.caption}</p>
      ) : null}

      <ReportClipDialog clipId={clip.id} open={reportOpen} onClose={() => setReportOpen(false)} />
    </article>
  );
}

/** Wrapper keeps reduced-motion/transparency fallbacks on overlay controls only. */
function MotionSafeOverlay({ children }: { children: ReactNode }) {
  return (
    <div className="pointer-events-none absolute inset-0 [&_button]:pointer-events-auto">
      {children}
    </div>
  );
}
