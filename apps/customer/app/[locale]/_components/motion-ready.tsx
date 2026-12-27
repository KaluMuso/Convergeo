"use client";

import { useEffect } from "react";

/** The entrance keyframes in globals.css; every other animation is left alone. */
const ENTRANCE_ANIMATIONS = new Set(["page-in", "v-fade-in"]);

/**
 * Adds `motion-ready` to <html> after first paint so entrance animations apply to
 * what appears later. Adding the class would also start them on everything already
 * on screen, which would fade out and back, so those are finished at once.
 */
export function MotionReady(): null {
  useEffect(() => {
    const id = requestAnimationFrame(() => {
      document.documentElement.classList.add("motion-ready");
      // Same frame, before paint: asking for the animations applies the new class.
      for (const animation of document.getAnimations?.() ?? []) {
        if (ENTRANCE_ANIMATIONS.has((animation as CSSAnimation).animationName)) {
          animation.finish();
        }
      }
    });
    return () => cancelAnimationFrame(id);
  }, []);
  return null;
}
