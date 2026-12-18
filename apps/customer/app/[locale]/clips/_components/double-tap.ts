/**
 * Double-tap detection for the playing clip (Reels/Kuaishou: double-tap to
 * like, single tap to pause). Pure, so it is tested without a DOM; the in-card
 * player (proposal P1/P2) calls it from its pointer handler.
 *
 * Two taps count as a double-tap when they land within `windowMs` of each other
 * and within `slopPx` of the same spot, so a quick swipe that starts with a tap
 * is not read as a like.
 */
export const DOUBLE_TAP_WINDOW_MS = 300;
export const DOUBLE_TAP_SLOP_PX = 24;

export type Tap = { x: number; y: number; t: number };

export function createDoubleTapDetector(
  windowMs: number = DOUBLE_TAP_WINDOW_MS,
  slopPx: number = DOUBLE_TAP_SLOP_PX,
) {
  let last: Tap | null = null;
  return function isDoubleTap(tap: Tap): boolean {
    const prev = last;
    if (
      prev &&
      tap.t - prev.t <= windowMs &&
      Math.abs(tap.x - prev.x) <= slopPx &&
      Math.abs(tap.y - prev.y) <= slopPx
    ) {
      // A third quick tap starts a new pair rather than liking again.
      last = null;
      return true;
    }
    last = tap;
    return false;
  };
}
