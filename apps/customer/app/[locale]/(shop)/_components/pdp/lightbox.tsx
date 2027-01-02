"use client";

import { chromeClass } from "@vergeo/ui/src/chrome";
import { glassClass } from "@vergeo/ui/src/glass";
import { CloudinaryImage } from "@vergeo/ui/src/media/cloudinary-image";
import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type HTMLAttributes,
  type KeyboardEvent as ReactKeyboardEvent,
  type PointerEvent as ReactPointerEvent,
  type ReactNode,
} from "react";

import { formatPdpGalleryIndicator } from "./gallery-labels";
import { isIllustrationImage } from "./illustration-marker";

export const MIN_ZOOM = 1;
export const MAX_ZOOM = 4;
/** Zoom applied by a click/tap or the + button. */
export const STEP_ZOOM = 2;
/** Two touch taps within this window (ms) and distance (px) count as a double-tap. */
export const DOUBLE_TAP_MS = 300;
export const DOUBLE_TAP_PX = 32;

export type LightboxLabels = {
  /** Accessible name of the "view full screen" control on the gallery. */
  open: string;
  dialog: string;
  close: string;
  previous: string;
  next: string;
  zoomIn: string;
  zoomOut: string;
  /** ICU-style template with {current} and {total}. */
  indicator: string;
  imagesTab?: string;
  /** Shown on AI illustrations; they are never the actual product. */
  illustrationLabel?: string;
};

export type LightboxProps = {
  images: Array<{ publicId: string; alt: string }>;
  initialIndex: number;
  cloudName?: string;
  labels: LightboxLabels;
  onClose: (lastIndex: number) => void;
  productTitle?: string;
  variantSummary?: string;
};

export function clampZoom(value: number): number {
  return Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, value));
}

/** Keep the pan offset inside the zoomed image so it can't be dragged off-screen. */
export function clampPan(
  offset: { x: number; y: number },
  zoom: number,
  box: { width: number; height: number },
): { x: number; y: number } {
  const maxX = ((zoom - 1) * box.width) / 2;
  const maxY = ((zoom - 1) * box.height) / 2;
  return {
    x: Math.min(maxX, Math.max(-maxX, offset.x)),
    y: Math.min(maxY, Math.max(-maxY, offset.y)),
  };
}

function usePrefersReducedMotion(): boolean {
  const [reduced, setReduced] = useState(false);
  useEffect(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
      return;
    }
    const query = window.matchMedia("(prefers-reduced-motion: reduce)");
    const update = () => setReduced(query.matches);
    update();
    query.addEventListener?.("change", update);
    return () => query.removeEventListener?.("change", update);
  }, []);
  return reduced;
}

const FOCUSABLE = 'button:not([disabled]), [href], [tabindex]:not([tabindex="-1"])';

/**
 * Full-screen image viewer with zoom. Dependency-free:
 * - touch: pinch to zoom, drag to pan, swipe left/right (at 1x) to change image
 * - desktop: wheel to zoom, click to toggle zoom, drag to pan
 * - keyboard: ←/→ change image, +/- zoom, 0 resets, Escape closes; focus is trapped
 *   and returned to the opener on close.
 */
export function Lightbox({
  images,
  initialIndex,
  cloudName,
  labels,
  onClose,
  productTitle,
  variantSummary,
}: LightboxProps) {
  const total = images.length;
  const [index, setIndex] = useState(() => Math.min(Math.max(initialIndex, 0), total - 1));
  const [zoom, setZoom] = useState(MIN_ZOOM);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const reducedMotion = usePrefersReducedMotion();
  const dialogRef = useRef<HTMLDivElement>(null);
  const stageRef = useRef<HTMLDivElement>(null);
  const closeRef = useRef<HTMLButtonElement>(null);
  const openerRef = useRef<Element | null>(null);
  const pointers = useRef(new Map<number, { x: number; y: number }>());
  const gesture = useRef<{
    startDistance: number;
    startZoom: number;
    startX: number;
    startY: number;
    startPan: { x: number; y: number };
    moved: boolean;
  } | null>(null);
  const lastTap = useRef<{ time: number; x: number; y: number } | null>(null);

  const stageBox = useCallback(() => {
    const rect = stageRef.current?.getBoundingClientRect();
    return { width: rect?.width || 1, height: rect?.height || 1 };
  }, []);

  const applyZoom = useCallback(
    (next: number) => {
      const clamped = clampZoom(next);
      setZoom(clamped);
      setPan((current) =>
        clamped === MIN_ZOOM ? { x: 0, y: 0 } : clampPan(current, clamped, stageBox()),
      );
    },
    [stageBox],
  );

  const go = useCallback(
    (delta: number) => {
      setIndex((current) => Math.min(Math.max(current + delta, 0), total - 1));
      setZoom(MIN_ZOOM);
      setPan({ x: 0, y: 0 });
    },
    [total],
  );

  const close = useCallback(() => onClose(index), [index, onClose]);

  // Focus management + body scroll lock.
  useEffect(() => {
    openerRef.current = document.activeElement;
    closeRef.current?.focus();
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = previousOverflow;
      const opener = openerRef.current;
      if (opener instanceof HTMLElement) {
        opener.focus();
      }
    };
  }, []);

  const onKeyDown = useCallback(
    (event: ReactKeyboardEvent<HTMLDivElement>) => {
      switch (event.key) {
        case "Escape":
          event.preventDefault();
          close();
          return;
        case "ArrowLeft":
          event.preventDefault();
          go(-1);
          return;
        case "ArrowRight":
          event.preventDefault();
          go(1);
          return;
        case "+":
        case "=":
          event.preventDefault();
          applyZoom(zoom + 1);
          return;
        case "-":
          event.preventDefault();
          applyZoom(zoom - 1);
          return;
        case "0":
          event.preventDefault();
          applyZoom(MIN_ZOOM);
          return;
        case "Tab": {
          const all = Array.from(dialogRef.current?.querySelectorAll<HTMLElement>(FOCUSABLE) ?? []);
          // Skip hidden controls (the desktop-only side panel on phones). Where nothing reports a
          // layout box (jsdom), keep the full list.
          const shown = all.filter((node) => node.getClientRects().length > 0);
          const nodes = shown.length > 0 ? shown : all;
          if (nodes.length === 0) {
            return;
          }
          const first = nodes[0];
          const last = nodes[nodes.length - 1];
          if (event.shiftKey && document.activeElement === first) {
            event.preventDefault();
            last?.focus();
          } else if (!event.shiftKey && document.activeElement === last) {
            event.preventDefault();
            first?.focus();
          }
          return;
        }
        default:
      }
    },
    [applyZoom, close, go, zoom],
  );

  // Wheel zoom needs preventDefault to stop the page scrolling, but React attaches
  // wheel listeners as passive (preventDefault is ignored and logs a warning), so
  // bind a native non-passive listener. zoomRef keeps the handler stable.
  const zoomRef = useRef(zoom);
  zoomRef.current = zoom;
  const hasImage = Boolean(images[index]);
  useEffect(() => {
    const stage = stageRef.current;
    if (!stage) {
      return;
    }
    const onWheel = (event: WheelEvent) => {
      event.preventDefault();
      applyZoom(zoomRef.current * (event.deltaY < 0 ? 1.2 : 1 / 1.2));
    };
    stage.addEventListener("wheel", onWheel, { passive: false });
    return () => stage.removeEventListener("wheel", onWheel);
  }, [applyZoom, hasImage]);

  const onPointerDown = useCallback(
    (event: ReactPointerEvent<HTMLDivElement>) => {
      event.currentTarget.setPointerCapture?.(event.pointerId);
      pointers.current.set(event.pointerId, {
        x: event.clientX,
        y: event.clientY,
      });
      const points = [...pointers.current.values()];
      const [a, b] = points;
      gesture.current = {
        startDistance: a && b ? Math.hypot(a.x - b.x, a.y - b.y) : 0,
        startZoom: zoom,
        startX: event.clientX,
        startY: event.clientY,
        startPan: pan,
        moved: gesture.current?.moved ?? false,
      };
      if (points.length === 1 && gesture.current) {
        gesture.current.moved = false;
      }
    },
    [pan, zoom],
  );

  const onPointerMove = useCallback(
    (event: ReactPointerEvent<HTMLDivElement>) => {
      if (!pointers.current.has(event.pointerId) || !gesture.current) {
        return;
      }
      pointers.current.set(event.pointerId, {
        x: event.clientX,
        y: event.clientY,
      });
      const points = [...pointers.current.values()];
      const start = gesture.current;
      if (points.length >= 2 && start.startDistance > 0) {
        const [a, b] = points;
        if (a && b) {
          start.moved = true;
          applyZoom((start.startZoom * Math.hypot(a.x - b.x, a.y - b.y)) / start.startDistance);
        }
        return;
      }
      const dx = event.clientX - start.startX;
      const dy = event.clientY - start.startY;
      if (Math.abs(dx) > 6 || Math.abs(dy) > 6) {
        start.moved = true;
      }
      if (zoom > MIN_ZOOM) {
        setPan(clampPan({ x: start.startPan.x + dx, y: start.startPan.y + dy }, zoom, stageBox()));
      }
    },
    [applyZoom, stageBox, zoom],
  );

  const onPointerUp = useCallback(
    (event: ReactPointerEvent<HTMLDivElement>) => {
      const start = gesture.current;
      pointers.current.delete(event.pointerId);
      if (pointers.current.size > 0 || !start) {
        return;
      }
      gesture.current = null;
      const dx = event.clientX - start.startX;
      if (!start.moved) {
        if (event.pointerType === "touch" || event.pointerType === "pen") {
          // Touch: a single tap does nothing (so it cannot fight swipe/pinch);
          // a double-tap toggles zoom, like native photo viewers.
          const now = event.timeStamp || Date.now();
          const prev = lastTap.current;
          if (
            prev &&
            now - prev.time <= DOUBLE_TAP_MS &&
            Math.hypot(event.clientX - prev.x, event.clientY - prev.y) <= DOUBLE_TAP_PX
          ) {
            lastTap.current = null;
            applyZoom(zoom > MIN_ZOOM ? MIN_ZOOM : STEP_ZOOM);
          } else {
            lastTap.current = { time: now, x: event.clientX, y: event.clientY };
          }
          return;
        }
        // Mouse click toggles zoom.
        applyZoom(zoom > MIN_ZOOM ? MIN_ZOOM : STEP_ZOOM);
        return;
      }
      if (zoom === MIN_ZOOM && Math.abs(dx) > 50) {
        go(dx < 0 ? 1 : -1);
      }
    },
    [applyZoom, go, zoom],
  );

  const image = images[index];
  if (!image) {
    return null;
  }

  const showSidePanel = Boolean(productTitle);

  return (
    <div
      ref={dialogRef}
      role="dialog"
      aria-modal="true"
      aria-label={labels.dialog}
      data-testid="pdp-lightbox"
      onKeyDown={onKeyDown}
      className="v-glass-scrim fixed inset-0 z-[90] text-text"
    >
      <div
        data-testid="pdp-lightbox-panel"
        className={`${glassClass("overlay")} absolute inset-0 flex flex-col overflow-hidden`}
      >
        <div className={`${chromeClass("top")} flex items-center justify-between gap-2 px-3 py-2`}>
          <div className="flex min-w-0 flex-col">
            {productTitle ? (
              <p
                data-testid="pdp-lightbox-title"
                className="m-0 truncate text-sm font-semibold text-text lg:hidden"
              >
                {productTitle}
              </p>
            ) : null}
            <p
              aria-live="polite"
              data-testid="pdp-lightbox-indicator"
              className="m-0 text-xs text-text-2"
            >
              {formatPdpGalleryIndicator(labels.indicator, index + 1, total)}
            </p>
          </div>
          <div className="flex items-center gap-1">
            <button
              type="button"
              aria-label={labels.zoomOut}
              data-testid="pdp-lightbox-zoom-out"
              onClick={() => applyZoom(zoom - 1)}
              disabled={zoom <= MIN_ZOOM}
              className="inline-flex min-h-11 min-w-11 items-center justify-center rounded text-xl disabled:opacity-40"
            >
              <span aria-hidden="true">−</span>
            </button>
            <button
              type="button"
              aria-label={labels.zoomIn}
              data-testid="pdp-lightbox-zoom-in"
              onClick={() => applyZoom(zoom + 1)}
              disabled={zoom >= MAX_ZOOM}
              className="inline-flex min-h-11 min-w-11 items-center justify-center rounded text-xl disabled:opacity-40"
            >
              <span aria-hidden="true">+</span>
            </button>
            <button
              ref={closeRef}
              type="button"
              aria-label={labels.close}
              data-testid="pdp-lightbox-close"
              onClick={close}
              className="inline-flex min-h-11 min-w-11 items-center justify-center rounded text-xl"
            >
              <span aria-hidden="true">×</span>
            </button>
          </div>
        </div>

        <div
          className={
            showSidePanel
              ? "grid min-h-0 flex-1 grid-cols-1 lg:grid-cols-[minmax(0,1.2fr)_minmax(16rem,22rem)]"
              : "flex min-h-0 flex-1 flex-col"
          }
        >
          <div
            ref={stageRef}
            data-testid="pdp-lightbox-stage"
            data-zoom={zoom.toFixed(2)}
            className="relative flex min-h-0 flex-1 items-center justify-center overflow-hidden"
            style={{
              touchAction: "none",
              overscrollBehavior: "contain",
              cursor: zoom > MIN_ZOOM ? "zoom-out" : "zoom-in",
            }}
            onPointerDown={onPointerDown}
            onPointerMove={onPointerMove}
            onPointerUp={onPointerUp}
            onPointerCancel={onPointerUp}
          >
            <MotionWrap reduced={reducedMotion} pan={pan} zoom={zoom}>
              <CloudinaryImage
                publicId={image.publicId}
                alt={image.alt}
                ratio="4/3"
                cloudName={cloudName}
                width={1600}
                className="product-photo"
                sizes="100vw"
                priority
              />
            </MotionWrap>
            {labels.illustrationLabel && isIllustrationImage(image.publicId) ? (
              <span
                data-testid="pdp-lightbox-illustration-label"
                className="pointer-events-none absolute bottom-3 left-3 rounded-md bg-surface/90 px-2 py-1 text-xs font-medium text-text-1 shadow-sm"
              >
                {labels.illustrationLabel}
              </span>
            ) : null}
            {total > 1 ? (
              <div className="absolute inset-y-0 flex w-full items-center justify-between px-1">
                <button
                  type="button"
                  aria-label={labels.previous}
                  data-testid="pdp-lightbox-prev"
                  onClick={() => go(-1)}
                  disabled={index === 0}
                  className={`inline-flex min-h-11 min-w-11 items-center justify-center rounded-full text-2xl disabled:opacity-40 ${glassClass("card")}`}
                >
                  <span aria-hidden="true">‹</span>
                </button>
                <button
                  type="button"
                  aria-label={labels.next}
                  data-testid="pdp-lightbox-next"
                  onClick={() => go(1)}
                  disabled={index === total - 1}
                  className={`inline-flex min-h-11 min-w-11 items-center justify-center rounded-full text-2xl disabled:opacity-40 ${glassClass("card")}`}
                >
                  <span aria-hidden="true">›</span>
                </button>
              </div>
            ) : null}
          </div>

          {showSidePanel ? (
            <aside className="hidden min-h-0 flex-col gap-3 overflow-y-auto border-l border-[var(--glass-border)] p-4 lg:flex">
              {productTitle ? (
                <h2 className="m-0 text-base font-semibold text-text">{productTitle}</h2>
              ) : null}
              {variantSummary ? <p className="m-0 text-sm text-text-2">{variantSummary}</p> : null}
              {labels.imagesTab ? (
                <p className="m-0 text-xs font-medium uppercase tracking-wide text-text-3">
                  {labels.imagesTab}
                </p>
              ) : null}
              <MotionGrid
                images={images}
                index={index}
                cloudName={cloudName}
                illustrationLabel={labels.illustrationLabel}
                pick={setIndex}
                resetZoom={() => {
                  setZoom(MIN_ZOOM);
                  setPan({ x: 0, y: 0 });
                }}
              />
            </aside>
          ) : null}
        </div>
      </div>
    </div>
  );
}

function MotionWrap({
  children,
  pan,
  zoom,
  reduced,
}: {
  children: ReactNode;
  pan: { x: number; y: number };
  zoom: number;
  reduced: boolean;
}) {
  return (
    <div
      className="w-full max-w-3xl"
      style={{
        transform: `translate3d(${pan.x}px, ${pan.y}px, 0) scale(${zoom})`,
        transition: reduced ? "none" : "transform var(--dur, 160ms) var(--ease-out, ease-out)",
      }}
    >
      {children}
    </div>
  );
}

function MotionGrid({
  images,
  index,
  cloudName,
  illustrationLabel,
  pick,
  resetZoom,
}: {
  images: Array<{ publicId: string; alt: string }>;
  index: number;
  cloudName?: string;
  illustrationLabel?: string;
  pick: (index: number) => void;
  resetZoom: () => void;
}) {
  return (
    <MotionSafeWrapper data-testid="pdp-lightbox-thumb-grid" className="grid grid-cols-4 gap-2">
      {images.map((thumb, thumbIndex) => (
        <button
          key={`${thumb.publicId}-${thumbIndex}`}
          type="button"
          aria-current={thumbIndex === index}
          onClick={() => {
            pick(thumbIndex);
            resetZoom();
          }}
          className={[
            "relative aspect-square overflow-hidden rounded border bg-surface",
            thumbIndex === index ? "border-2 border-primary" : "border-border",
          ].join(" ")}
        >
          <CloudinaryImage
            publicId={thumb.publicId}
            alt=""
            width={360}
            ratio="1/1"
            cloudName={cloudName}
            className="h-full w-full product-photo"
          />
          {illustrationLabel && isIllustrationImage(thumb.publicId) ? (
            <span
              data-testid={`pdp-lightbox-thumb-illustration-${thumbIndex}`}
              className="pointer-events-none absolute inset-x-0 bottom-0 bg-surface/90 px-1 text-center text-[10px] leading-4 text-text-1"
            >
              {illustrationLabel}
            </span>
          ) : null}
        </button>
      ))}
    </MotionSafeWrapper>
  );
}

function MotionSafeWrapper({ className, children, ...rest }: HTMLAttributes<HTMLDivElement>) {
  return (
    <div className={["motion-safe", className].filter(Boolean).join(" ")} {...rest}>
      {children}
    </div>
  );
}
