"use client";

import { useEffect } from "react";

/** Adds `motion-ready` to <html> after first paint so entrance animations skip the SSR frame. */
export function MotionReady(): null {
  useEffect(() => {
    const id = requestAnimationFrame(() => {
      document.documentElement.classList.add("motion-ready");
    });
    return () => cancelAnimationFrame(id);
  }, []);
  return null;
}
