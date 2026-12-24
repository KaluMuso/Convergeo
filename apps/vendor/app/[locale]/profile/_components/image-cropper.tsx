"use client";

import { useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { Button } from "../../listings/new/_lib/ui";

import { clampOffset, cropGeometry, renderCrop, type CropState } from "./image-cropper-math";

export type ImageCropperKind = "cover" | "logo";

type ImageCropperProps = {
  file: File;
  kind: ImageCropperKind;
  shopName?: string;
  busy?: boolean;
  onCancel: () => void;
  onConfirm: (cropped: File) => void;
};

/** Output sizes. Cover is 21:9 (what the storefront shows); logo is square. */
const OUTPUT = {
  cover: { width: 1260, height: 540, mime: "image/jpeg", ext: "jpg" },
  logo: { width: 512, height: 512, mime: "image/png", ext: "png" },
} as const;
const FRAME_ASPECT = { cover: 21 / 9, logo: 1 } as const;
/** Desktop storefront shows the cover as a wide band: the centre of the 21:9 crop. */
const DESKTOP_BAND_ASPECT = 5.5;
const MAX_ZOOM = 4;
const NUDGE = 12;

export function ImageCropper({
  file,
  kind,
  shopName = "",
  busy = false,
  onCancel,
  onConfirm,
}: ImageCropperProps) {
  const t = useTranslations("vendor");
  const frameRef = useRef<HTMLDivElement>(null);
  const phoneRef = useRef<HTMLCanvasElement>(null);
  const desktopRef = useRef<HTMLCanvasElement>(null);
  const dragRef = useRef<{ x: number; y: number; ox: number; oy: number } | null>(null);
  const [image, setImage] = useState<HTMLImageElement | null>(null);
  const [loadError, setLoadError] = useState(false);
  const [frameWidth, setFrameWidth] = useState(300);
  const [state, setState] = useState<CropState>({ zoom: 1, x: 0, y: 0 });

  const aspect = FRAME_ASPECT[kind];
  const frameHeight = Math.round(frameWidth / aspect);
  const letterbox = kind === "logo";

  useEffect(() => {
    let active = true;
    const url = URL.createObjectURL(file);
    const img = new Image();
    img.onload = () => {
      if (active) setImage(img);
    };
    img.onerror = () => {
      if (active) setLoadError(true);
    };
    img.src = url;
    return () => {
      active = false;
      URL.revokeObjectURL(url);
    };
  }, [file]);

  useEffect(() => {
    const el = frameRef.current;
    if (!el) return;
    const measure = () => setFrameWidth(Math.max(200, Math.round(el.clientWidth)));
    measure();
    if (typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  const geometry = useMemo(
    () =>
      image
        ? cropGeometry({
            imageWidth: image.naturalWidth,
            imageHeight: image.naturalHeight,
            frameWidth,
            frameHeight,
            state,
            letterbox,
          })
        : null,
    [image, frameWidth, frameHeight, state, letterbox],
  );

  // Live previews: the real crop drawn small, then the desktop band cut from its centre.
  useEffect(() => {
    if (!image || !geometry) return;
    const frame = { width: frameWidth, height: frameHeight };
    const phone = phoneRef.current;
    if (phone) {
      const pw = kind === "cover" ? 280 : 96;
      phone.width = pw;
      phone.height = Math.round(pw / aspect);
      renderCrop(phone, image, geometry, frame, { round: kind === "logo" });
    }
    const desktop = desktopRef.current;
    if (desktop && kind === "cover") {
      const full = document.createElement("canvas");
      full.width = 560;
      full.height = Math.round(560 / aspect);
      renderCrop(full, image, geometry, frame, {});
      desktop.width = 560;
      desktop.height = Math.round(560 / DESKTOP_BAND_ASPECT);
      desktop
        .getContext("2d")
        ?.drawImage(
          full,
          0,
          (full.height - desktop.height) / 2,
          full.width,
          desktop.height,
          0,
          0,
          desktop.width,
          desktop.height,
        );
    }
  }, [image, geometry, frameWidth, frameHeight, kind, aspect]);

  const update = useCallback(
    (next: Partial<CropState>) => {
      if (!image) return;
      setState((prev) => {
        const merged = { ...prev, ...next };
        const g = cropGeometry({
          imageWidth: image.naturalWidth,
          imageHeight: image.naturalHeight,
          frameWidth,
          frameHeight,
          state: merged,
          letterbox,
        });
        return { ...merged, ...clampOffset(g, merged, { width: frameWidth, height: frameHeight }) };
      });
    },
    [image, frameWidth, frameHeight, letterbox],
  );

  const confirm = useCallback(() => {
    if (!image || !geometry) return;
    const out = OUTPUT[kind];
    const canvas = document.createElement("canvas");
    canvas.width = out.width;
    canvas.height = out.height;
    renderCrop(
      canvas,
      image,
      geometry,
      { width: frameWidth, height: frameHeight },
      {
        background: out.mime === "image/jpeg" ? "#ffffff" : undefined,
      },
    );
    canvas.toBlob(
      (blob) => {
        if (!blob) {
          setLoadError(true);
          return;
        }
        onConfirm(new File([blob], `${kind}-cropped.${out.ext}`, { type: out.mime }));
      },
      out.mime,
      0.88,
    );
  }, [image, geometry, kind, frameWidth, frameHeight, onConfirm]);

  const minZoom = 1;
  const title = t(`profile.crop.${kind}Title`);

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={title}
      data-testid="image-cropper"
      className="fixed inset-0 z-50 flex items-end justify-center bg-black/60 p-0 sm:items-center sm:p-4"
    >
      <div className="max-h-full w-full max-w-lg space-y-3 overflow-y-auto rounded-t-2xl bg-surface p-4 sm:rounded-2xl">
        <h3 className="text-base font-semibold text-text">{title}</h3>
        <p className="text-xs text-text-3">{t("profile.crop.help")}</p>
        {loadError ? (
          <p role="alert" className="text-sm text-danger">
            {t("profile.crop.loadFailed")}
          </p>
        ) : null}
        <div
          ref={frameRef}
          role="application"
          tabIndex={0}
          aria-label={t("profile.crop.frameLabel")}
          data-testid="crop-frame"
          className={`relative mx-auto w-full touch-none select-none overflow-hidden rounded-xl border border-border bg-bg-2 focus-visible:outline-none focus-visible:shadow-focusRing ${kind === "logo" ? "max-w-[280px]" : ""}`}
          style={{ height: frameHeight }}
          onPointerDown={(event) => {
            event.currentTarget.setPointerCapture?.(event.pointerId);
            dragRef.current = { x: event.clientX, y: event.clientY, ox: state.x, oy: state.y };
          }}
          onPointerMove={(event) => {
            const d = dragRef.current;
            if (d) update({ x: d.ox + event.clientX - d.x, y: d.oy + event.clientY - d.y });
          }}
          onPointerUp={() => (dragRef.current = null)}
          onPointerCancel={() => (dragRef.current = null)}
          onKeyDown={(event) => {
            const step = NUDGE;
            if (event.key === "ArrowLeft") update({ x: state.x + step });
            else if (event.key === "ArrowRight") update({ x: state.x - step });
            else if (event.key === "ArrowUp") update({ y: state.y + step });
            else if (event.key === "ArrowDown") update({ y: state.y - step });
            else if (event.key === "+" || event.key === "=")
              update({ zoom: Math.min(MAX_ZOOM, state.zoom + 0.1) });
            else if (event.key === "-") update({ zoom: Math.max(minZoom, state.zoom - 0.1) });
            else return;
            event.preventDefault();
          }}
        >
          {image && geometry ? (
            <img
              src={image.src}
              alt=""
              draggable={false}
              className="pointer-events-none absolute max-w-none"
              style={{
                width: geometry.drawWidth,
                height: geometry.drawHeight,
                left: geometry.drawX,
                top: geometry.drawY,
              }}
            />
          ) : null}
          {kind === "cover" ? (
            <div
              aria-hidden
              data-testid="crop-safe-zone"
              className="pointer-events-none absolute inset-y-[10%] left-[20%] right-[20%] rounded-md border-2 border-dashed border-white/90 shadow-[0_0_0_1px_rgba(0,0,0,0.35)]"
            >
              <span className="absolute left-1 top-1 rounded bg-black/60 px-1 text-xs font-semibold text-white">
                {t("profile.cover.safeZone")}
              </span>
            </div>
          ) : (
            <div
              aria-hidden
              className="pointer-events-none absolute inset-0 rounded-full border-2 border-dashed border-white/90 shadow-[0_0_0_1px_rgba(0,0,0,0.35)]"
            />
          )}
        </div>
        <label className="flex items-center gap-3 text-sm text-text-2">
          <span className="shrink-0">{t("profile.crop.zoom")}</span>
          <input
            type="range"
            min={minZoom}
            max={MAX_ZOOM}
            step={0.01}
            value={state.zoom}
            aria-label={t("profile.crop.zoom")}
            data-testid="crop-zoom"
            className="min-h-11 w-full"
            onChange={(event) => update({ zoom: Number(event.target.value) })}
          />
        </label>
        <div className="space-y-2">
          <p className="text-xs font-semibold text-text-2">{t("profile.crop.preview")}</p>
          <div className="flex flex-col items-start gap-3">
            <figure className="m-0 space-y-1">
              <canvas
                ref={phoneRef}
                data-testid="crop-preview-phone"
                className={
                  kind === "logo"
                    ? "rounded-full border border-border"
                    : "rounded border border-border"
                }
                aria-hidden
              />
              <figcaption className="text-xs text-text-3">
                {kind === "logo"
                  ? shopName || t("profile.crop.previewLogo")
                  : t("profile.crop.previewPhone")}
              </figcaption>
            </figure>
            {kind === "cover" ? (
              <figure className="m-0 w-full min-w-0 space-y-1">
                <canvas
                  ref={desktopRef}
                  data-testid="crop-preview-desktop"
                  className="w-full max-w-[420px] rounded border border-border"
                  aria-hidden
                />
                <figcaption className="text-xs text-text-3">
                  {t("profile.crop.previewDesktop")}
                </figcaption>
              </figure>
            ) : null}
          </div>
        </div>
        <div className="flex flex-wrap justify-end gap-2 pt-1">
          <Button
            type="button"
            variant="ghost"
            loadingLabel={t("profile.crop.reset")}
            onClick={() => setState({ zoom: 1, x: 0, y: 0 })}
            disabled={busy}
          >
            {t("profile.crop.reset")}
          </Button>
          <Button
            type="button"
            variant="secondary"
            loadingLabel={t("profile.crop.cancel")}
            onClick={onCancel}
            disabled={busy}
          >
            {t("profile.crop.cancel")}
          </Button>
          <Button
            type="button"
            variant="primary"
            onClick={confirm}
            disabled={!image || busy}
            loading={busy}
            loadingLabel={t("profile.crop.saving")}
            data-testid="crop-confirm"
          >
            {t("profile.crop.confirm")}
          </Button>
        </div>
      </div>
    </div>
  );
}
