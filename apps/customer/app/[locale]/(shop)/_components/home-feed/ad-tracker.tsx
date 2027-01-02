"use client";

import { lazy, Suspense, useEffect, useRef, useState, type ReactNode } from "react";

import { recordAdEvent } from "./ad-events";

import type { AdCreative } from "./feed-types";

const OutsideAdSheet = lazy(() => import("./outside-ad-sheet"));

/** Same feature check as the shared Modal: Safari 14 to 15.3 has no showModal(). */
function supportsDialogModal(): boolean {
  if (typeof HTMLDialogElement === "undefined") return false;
  try {
    return typeof document.createElement("dialog").showModal === "function";
  } catch {
    return false;
  }
}

/** Counts one impression when ≥50% visible and a click on activation. */
export function AdTracker({
  placementId,
  outsideAd,
  children,
}: {
  placementId: string;
  outsideAd?: AdCreative | undefined;
  children: ReactNode;
}) {
  const [trigger, setTrigger] = useState<HTMLAnchorElement | null>(null);
  useEffect(() => {
    if (!trigger) return;
    const dismiss = () => setTrigger(null);
    window.addEventListener("popstate", dismiss);
    return () => {
      window.removeEventListener("popstate", dismiss);
      trigger.focus({ preventScroll: true });
    };
  }, [trigger]);

  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const node = ref.current;
    if (!node || typeof IntersectionObserver === "undefined") return;
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) {
          recordAdEvent(placementId, "impression");
          observer.disconnect();
        }
      },
      { threshold: 0.5 },
    );
    observer.observe(node);
    return () => observer.disconnect();
  }, [placementId]);

  return (
    <>
      <div
        ref={ref}
        onClickCapture={(event) => {
          recordAdEvent(placementId, "click");
          if (!outsideAd || !(event.target instanceof Element)) return;
          const link = event.target.closest("a");
          if (!link) return;
          // No native dialog: keep the normal link so the advert's page still opens.
          if (!supportsDialogModal()) return;
          event.preventDefault();
          if (trigger) return;
          link.focus({ preventScroll: true });
          window.history.pushState({ outsideAd: placementId }, "");
          setTrigger(link);
        }}
      >
        {children}
      </div>
      {trigger && outsideAd && (
        <Suspense fallback={null}>
          <OutsideAdSheet ad={outsideAd} />
        </Suspense>
      )}
    </>
  );
}
