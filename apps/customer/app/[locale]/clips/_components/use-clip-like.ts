"use client";

import { useRouter } from "next/navigation";
import { useCallback, useRef, useState } from "react";

import { setClipLike } from "../../../../lib/engagement-api";

import type { Clip } from "./types";

/**
 * Like state for one clip (pilot, 12 Dec 2026).
 *
 * Lives on the card, not in the button, so the heart button and a double-tap
 * on the playing clip (wired with the in-card player, proposal P1/P2) share one
 * state and one request. The heart fills at once and goes back if the server
 * says no. A signed-out shopper is sent to sign in and back, as Follow does.
 *
 * The feed does not yet say whether this shopper already liked a clip, so the
 * heart starts empty; liking again is a no-op on the server and returns the
 * real state, so the count never double-counts.
 */
export function useClipLike(clip: Clip, locale: string) {
  const router = useRouter();
  const [liked, setLiked] = useState(false);
  const [count, setCount] = useState(clip.like_count);
  const inFlight = useRef(false);

  const send = useCallback(
    async (next: boolean) => {
      if (inFlight.current) {
        return;
      }
      inFlight.current = true;
      const before = { liked, count };
      setLiked(next);
      setCount((c) => Math.max(0, c + (next ? 1 : -1)));
      const result = await setClipLike(clip.id, next);
      inFlight.current = false;
      if (result === "signed_out") {
        setLiked(before.liked);
        setCount(before.count);
        const back = typeof window !== "undefined" ? window.location.pathname : `/${locale}`;
        router.push(`/${locale}/login?next=${encodeURIComponent(back)}`);
        return;
      }
      if (!result) {
        setLiked(before.liked);
        setCount(before.count);
        return;
      }
      setLiked(result.liked);
      setCount(result.like_count);
    },
    [clip.id, count, liked, locale, router],
  );

  /** Heart button: like or remove the like. */
  const toggle = useCallback(() => send(!liked), [liked, send]);
  /** Double-tap: only ever likes, as on Reels and Kuaishou. */
  const like = useCallback(() => (liked ? Promise.resolve() : send(true)), [liked, send]);

  return { liked, count, toggle, like };
}
