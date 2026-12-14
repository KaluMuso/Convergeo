"use client";

import Image from "next/image";
import Link from "next/link";
import { useLocale, useTranslations } from "next-intl";

import { FollowVendorButton } from "../../(shop)/_components/directory/follow-vendor-button";

import { ClipLikeButton } from "./like-button";
import { ClipShareButton } from "./share-button";
import { SizeChip } from "./size-chip";
import { useClipLike } from "./use-clip-like";

import type { Clip } from "./types";

/**
 * M17-P04 — one poster-first card.
 *
 * The card renders **no `<video>` of its own**. D-V6 gives the whole feed exactly
 * one recycled element, owned by the container; a per-card `<video>` is how a
 * feed ends up holding twenty decoders and a hundred megabytes of buffer.
 *
 * `caption` is untrusted vendor text and is rendered as a text node — never as
 * HTML, and never through `dangerouslySetInnerHTML`.
 */
export function ClipCard({
  clip,
  index,
  active,
  playing,
  nearby,
  sizeBytes,
  onPlay,
  paused = false,
  onTogglePause,
  children,
}: {
  clip: Clip;
  index: number;
  active: boolean;
  playing: boolean;
  nearby: boolean;
  sizeBytes: number | null;
  onPlay: (clipId: string) => void;
  /** The playing clip was paused by a tap; its source stays loaded. */
  paused?: boolean;
  /** Tap on a playing (or paused) clip toggles pause, as on Reels and Shorts. */
  onTogglePause?: (clipId: string) => void;
  /** M17-P05 mounts the shoppable overlay here. See the container. */
  children?: React.ReactNode;
}) {
  const t = useTranslations("clips");
  const locale = useLocale();
  const vendorName = clip.vendor.display_name ?? "";
  const like = useClipLike(clip, locale);
  // Not playing, or paused by the visitor: the poster shows and a tap (re)starts.
  const showPlay = !playing || paused;
  const onTapSurface = () => (playing ? onTogglePause?.(clip.id) : onPlay(clip.id));

  return (
    <section
      data-testid="clip-card"
      data-clip-id={clip.id}
      data-clip-index={index}
      data-active={active ? "true" : "false"}
      aria-label={t("a11y.clipLabel", { vendor: vendorName })}
      className="relative flex h-[100dvh] w-full snap-start snap-always items-center justify-center overflow-hidden bg-bg-2"
    >
      {/* Poster-first: nothing but this WebP is fetched until an explicit tap.
          Cards beyond viewport +/-1 render no <img> at all, so scrolling past
          fifty clips does not queue fifty poster requests. */}
      {nearby && clip.poster_url ? (
        // `next/image` rather than a raw <img>: the repo's image lint forbids raw
        // <img> in the customer app, and the optimiser is what keeps a poster
        // inside the 25 KB the D-V1 poster-first budget assumes. `sizes` is 100vw
        // because the card fills the viewport — anything else would fetch a
        // wider source than a 360px phone can use.
        <Image
          src={clip.poster_url}
          alt={t("a11y.posterAlt", { vendor: vendorName })}
          data-testid="clip-poster"
          fill
          sizes="100vw"
          // Only the first card gets priority (preloaded with the page). The
          // cards above and below are rendered only while they are one swipe
          // away (viewport +/-1), so their posters load now rather than when the
          // swipe lands: a lazy poster shows a blank card for a beat on a slow
          // bundle, which is the first thing that makes a feed feel slower than
          // Reels. At most two small WebP posters ahead, never video bytes.
          priority={index === 0}
          loading={index === 0 ? undefined : "eager"}
          className="absolute inset-0 h-full w-full object-cover"
        />
      ) : (
        <div
          aria-hidden
          className="absolute inset-0 bg-bg-2"
          data-testid="clip-poster-placeholder"
        />
      )}

      {/* Tap anywhere on the card: play, pause or resume, as on Reels and
          Shorts. While a clip plays the single <video> is pointer-events-none, so
          swipes reach the feed scroller and taps land here. Still an explicit
          tap, so no bytes move by accident. The labelled buttons below stay the
          controls for keyboards and screen readers, so this wide hit area is
          hidden from them and skipped by Tab. */}
      <button
        type="button"
        tabIndex={-1}
        aria-hidden
        data-testid="clip-poster-tap"
        onClick={onTapSurface}
        className="absolute inset-0 z-[5] h-full w-full cursor-pointer"
      />

      {/* Tap-to-play. The button *is* the play affordance — there is no hover
          state on a phone, and no gesture that starts a download by accident. */}
      {showPlay ? (
        <button
          type="button"
          data-testid="clip-play-button"
          onClick={onTapSurface}
          aria-label={t("player.play")}
          className="tap relative z-10 inline-flex min-h-11 min-w-11 items-center gap-2 rounded-full border border-border bg-surface/90 px-4 py-3 text-sm font-medium text-text focus-visible:outline-none focus-visible:shadow-focusRing"
        >
          <svg
            xmlns="http://www.w3.org/2000/svg"
            viewBox="0 0 24 24"
            fill="currentColor"
            className="h-5 w-5"
            aria-hidden
          >
            <path d="M8 5v14l11-7z" />
          </svg>
          <span>{t("player.tapToPlay")}</span>
        </button>
      ) : (
        <button
          type="button"
          data-testid="clip-pause-button"
          onClick={() => onTogglePause?.(clip.id)}
          aria-label={t("player.pause")}
          className="sr-only focus-visible:not-sr-only focus-visible:relative focus-visible:z-10 focus-visible:rounded-full focus-visible:border focus-visible:border-border focus-visible:bg-surface/90 focus-visible:px-4 focus-visible:py-3 focus-visible:text-sm focus-visible:text-text focus-visible:outline-none focus-visible:shadow-focusRing"
        >
          {t("player.pause")}
        </button>
      )}

      <div className="pointer-events-none absolute inset-x-0 bottom-0 z-20 flex flex-col gap-2 bg-gradient-to-t from-bg/90 to-transparent p-4 pb-24">
        <div className="pointer-events-auto flex flex-wrap items-center gap-2">
          {/* D-V5: the chip is next to the play control, before any byte moves. */}
          <SizeChip bytes={sizeBytes} />
          {clip.duration_s ? (
            <span className="rounded-full bg-surface/80 px-2 py-1 text-xs text-muted">
              {t("player.duration", { seconds: clip.duration_s })}
            </span>
          ) : null}
          <ClipLikeButton liked={like.liked} count={like.count} onToggle={like.toggle} />
          <ClipShareButton clipId={clip.id} vendorName={vendorName} />
        </div>

        {/* The shop line works like the creator line on Reels or Kuaishou: the
            name opens the shop, and Follow sits beside it (pilot decision,
            12 Dec 2026). The follow button reuses the store page's own one, so
            there is one follow, one sign-in redirect and one API. Every card has
            it: the follow list is read once and shared for a minute, so extra
            buttons cost no extra requests, and a clip no longer lacks Follow when
            the swipe position lags. */}
        <div className="pointer-events-auto flex flex-wrap items-center gap-2">
          {clip.vendor.slug ? (
            <Link
              href={`/${locale}/v/${clip.vendor.slug}`}
              aria-label={t("engagement.visitShop", { vendor: vendorName })}
              data-testid="clip-vendor-link"
              className="inline-flex min-h-11 items-center text-sm font-medium text-text underline-offset-2 hover:underline focus-visible:outline-none focus-visible:shadow-focusRing"
            >
              {t("feed.byVendor", { vendor: vendorName })}
            </Link>
          ) : (
            <p className="text-sm font-medium text-text">
              {t("feed.byVendor", { vendor: vendorName })}
            </p>
          )}
          {clip.vendor.vendor_id ? (
            <FollowVendorButton
              vendorId={clip.vendor.vendor_id}
              locale={locale}
              labels={{
                follow: t("engagement.follow"),
                following: t("engagement.following"),
                followedToast: t("engagement.followedToast", { vendor: vendorName }),
                viewFeed: t("engagement.viewFollowing"),
              }}
            />
          ) : null}
        </div>

        {clip.caption ? (
          <p
            data-testid="clip-caption"
            aria-label={t("a11y.captionLabel")}
            className="line-clamp-3 text-sm text-text"
          >
            {clip.caption}
          </p>
        ) : null}

        <p className="text-xs text-muted">{t("feed.viewCount", { count: clip.view_count })}</p>

        {/* ------------------------------------------------------------------
            M17-P05 OVERLAY MOUNT POINT
            The shoppable cart overlay renders here. This slot is intentionally
            empty and behaviourless: P05 owns the overlay entirely, and a stub
            with behaviour would be a second implementation to delete later.
            ------------------------------------------------------------------ */}
        <div data-testid="clip-overlay-slot" className="pointer-events-auto empty:hidden">
          {children}
        </div>
      </div>
    </section>
  );
}
