"use client";

import Link from "next/link";
import { useTranslations } from "next-intl";

import { FollowVendorButton } from "../../(shop)/_components/directory/follow-vendor-button";
import { ClipLikeButton } from "../_components/like-button";
import { useClipLike } from "../_components/use-clip-like";

import type { Clip } from "../_components/types";

/**
 * Like, shop link and Follow on the shared single-clip page, using the same
 * like state and Follow button as the feed, so a clip opened from a shared link
 * can be liked and its shop followed without going back to the feed.
 */
export function SharedClipActions({ clip, locale }: { clip: Clip; locale: string }) {
  const t = useTranslations("clips");
  const like = useClipLike(clip, locale);
  const vendorName = clip.vendor.display_name ?? "";

  return (
    <div className="flex flex-wrap items-center gap-2">
      <ClipLikeButton liked={like.liked} count={like.count} onToggle={like.toggle} />
      {clip.vendor.slug ? (
        <Link
          href={`/${locale}/v/${clip.vendor.slug}`}
          aria-label={t("engagement.visitShop", { vendor: vendorName })}
          className="inline-flex min-h-11 items-center text-sm font-medium text-text underline-offset-2 hover:underline focus-visible:outline-none focus-visible:shadow-focusRing"
        >
          {t("engagement.visitShop", { vendor: vendorName })}
        </Link>
      ) : null}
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
  );
}
