"use client";

import { Modal } from "@vergeo/ui/src/modal";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { Button } from "../../listings/new/_lib/ui";

import { clampOffset, cropGeometry, renderCrop, type CropState } from "./image-cropper-math";

export type ImageCropperKind = "cover" | "logo";

type ImageCropperProps = {
  file: File;
  kind: ImageCropperKind;
  shopName?: string;
  /** True while the cropped file is uploading. */
  busy?: boolean;
  /** Shown inside the dialog when the upload failed; the crop is kept so it can be retried. */
  error?: string | null;
  onCancel: () => void;
  onConfirm: (cropped: File) => void;
};

/** Cover is 21:9 (what the storefront shows). Logos are square, or 7:4 when the picture is wide. */
const WIDE_LOGO_ASPECT = 1.5;
const OUTPUT = {
  cover: { width: 1260, height: 540, mime: "image/jpeg", ext: "jpg" },
  logo: { width: 512, height: 512, mime: "image/png", ext: "png" },
  logoWide: { width: 896, height: 512, mime: "image/png", ext: "png" },
} as const;
/** Desktop storefront shows the cover as a wide band: the centre of the 21:9 crop. */
const DESKTOP_BAND_ASPECT = 5.5;
const MAX_ZOOM = 4;
const NUDGE = 12;
/** Large phone photos are shrunk once so dragging stays smooth on cheap phones. */
const WORKING_EDGE = 2048;

type Source = {
  /** What we draw from (the photo, or a shrunk copy of it). */
  canvas: CanvasImageSource;
  width: number;
  height: number;
  /** Object URL of the original, for the on-screen picture. */
  url: string;
};

export function ImageCropper(props: ImageCropperProps) {
  const t = useTranslations("vendor");
  return (
    <Modal
      open
      onClose={props.onCancel}
      closeOnEscape={!props.busy}
      closeOnScrimClick={false}
      title={t(`profile.crop.${props.kind}Title`)}
      data-testid="image-cropper"
      panelStyle={{ width: "min(32rem, 100%)", maxHeight: "92dvh", overflowY: "auto" }}
    >
      <CropperBody {...props} />
    </Modal>
  );
}

function CropperBody({
  file,
  kind,
  shopName = "",
  busy = false,
  error = null,
  onCancel,
  onConfirm,
}: ImageCropperProps) {
  const t = useTranslations("vendor");
  const frameRef = useRef<HTMLDivElement>(null);
  const phoneRef = useRef<HTMLCanvasElement>(null);
  const desktopRef = useRef<HTMLCanvasElement>(null);
  const dragRef = useRef<{ id: number; x: number; y: number; ox: number; oy: number } | null>(null);
  const inFlightRef = useRef(false);
  const cancelledRef = useRef(false);
  const previousWidthRef = useRef<number | null>(null);
  const [source, setSource] = useState<Source | null>(null);
  const [loadError, setLoadError] = useState(false);
  const [frameWidth, setFrameWidth] = useState(300);
  const [state, setState] = useState<CropState>({ zoom: 1, x: 0, y: 0 });

  const imageAspect = source ? source.width / source.height : 1;
  const wideLogo = kind === "logo" && imageAspect > WIDE_LOGO_ASPECT;
  const aspect = kind === "cover" ? 21 / 9 : wideLogo ? 7 / 4 : 1;
  const frameHeight = frameWidth / aspect;
  const letterbox = kind === "logo";
  // A JPEG has no transparency: fill the letterbox bars white so the saved logo has no see-through bars.
  const opaqueLogo = kind === "logo" && file.type === "image/jpeg";
  const output = kind === "cover" ? OUTPUT.cover : wideLogo ? OUTPUT.logoWide : OUTPUT.logo;

  useEffect(() => {
    cancelledRef.current = false;
    return () => {
      cancelledRef.current = true;
    };
  }, []);

  useEffect(() => {
    let active = true;
    const url = URL.createObjectURL(file);
    const img = new Image();
    img.onload = () => {
      if (!active) return;
      if (!img.naturalWidth || !img.naturalHeight) {
        setLoadError(true);
        return;
      }
      const longest = Math.max(img.naturalWidth, img.naturalHeight);
      let canvas: CanvasImageSource = img;
      let width = img.naturalWidth;
      let height = img.naturalHeight;
      if (longest > WORKING_EDGE) {
        const k = WORKING_EDGE / longest;
        const small = document.createElement("canvas");
        small.width = Math.max(1, Math.round(width * k));
        small.height = Math.max(1, Math.round(height * k));
        small.getContext("2d")?.drawImage(img, 0, 0, small.width, small.height);
        canvas = small;
        width = small.width;
        height = small.height;
      }
      setSource({ canvas, width, height, url });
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
    const measure = () => setFrameWidth(Math.max(200, el.clientWidth));
    measure();
    if (typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  const geometry = useMemo(
    () =>
      source
        ? cropGeometry({
            imageWidth: source.width,
            imageHeight: source.height,
            frameWidth,
            frameHeight,
            state,
            letterbox,
          })
        : null,
    [source, frameWidth, frameHeight, state, letterbox],
  );

  const clamped = useCallback(
    (next: CropState): CropState => {
      if (!source) return next;
      const g = cropGeometry({
        imageWidth: source.width,
        imageHeight: source.height,
        frameWidth,
        frameHeight,
        state: next,
        letterbox,
      });
      return { ...next, ...clampOffset(g, next, { width: frameWidth, height: frameHeight }) };
    },
    [source, frameWidth, frameHeight, letterbox],
  );

  // Rotation or a resize changes the frame: rescale the pan and keep the picture covering it.
  useEffect(() => {
    const before = previousWidthRef.current;
    previousWidthRef.current = frameWidth;
    if (before === null || before === frameWidth) return;
    setState((prev) =>
      clamped({ ...prev, x: (prev.x * frameWidth) / before, y: (prev.y * frameWidth) / before }),
    );
  }, [frameWidth, clamped]);

  // The frame shape changes once, when a wide logo is detected.
  useEffect(() => {
    setState((prev) => clamped(prev));
  }, [wideLogo, clamped]);

  // Live previews, redrawn at most once per animation frame while dragging.
  useEffect(() => {
    if (!source || !geometry) return;
    const frame = { width: frameWidth, height: frameHeight };
    const id = requestAnimationFrame(() => {
      const phone = phoneRef.current;
      if (phone) {
        const pw = kind === "cover" ? 280 : wideLogo ? 168 : 96;
        phone.width = pw;
        phone.height = Math.round(pw / aspect);
        renderCrop(phone, source.canvas, geometry, frame, {
          round: kind === "logo" && !wideLogo,
          background: opaqueLogo ? "#ffffff" : undefined,
        });
      }
      const desktop = desktopRef.current;
      if (desktop && kind === "cover") {
        const full = document.createElement("canvas");
        full.width = 560;
        full.height = Math.round(560 / aspect);
        renderCrop(full, source.canvas, geometry, frame, {});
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
    });
    return () => cancelAnimationFrame(id);
  }, [source, geometry, frameWidth, frameHeight, kind, aspect, wideLogo, opaqueLogo]);

  const update = useCallback(
    (next: Partial<CropState>) =>
      setState((prev) => {
        // Zooming keeps the point under the centre in place: scale the pan with the zoom.
        const k = next.zoom !== undefined ? Math.max(1, next.zoom) / Math.max(1, prev.zoom) : 1;
        return clamped({ ...prev, x: prev.x * k, y: prev.y * k, ...next });
      }),
    [clamped],
  );

  const confirm = useCallback(() => {
    if (!source || !geometry || inFlightRef.current || busy) return;
    inFlightRef.current = true;
    const canvas = document.createElement("canvas");
    canvas.width = output.width;
    canvas.height = output.height;
    renderCrop(
      canvas,
      source.canvas,
      geometry,
      { width: frameWidth, height: frameHeight },
      { background: output.mime === "image/jpeg" || opaqueLogo ? "#ffffff" : undefined },
    );
    canvas.toBlob(
      (blob) => {
        inFlightRef.current = false;
        if (cancelledRef.current) return;
        if (!blob) {
          setLoadError(true);
          return;
        }
        onConfirm(new File([blob], `${kind}-cropped.${output.ext}`, { type: output.mime }));
      },
      output.mime,
      0.88,
    );
  }, [source, geometry, output, opaqueLogo, kind, frameWidth, frameHeight, onConfirm, busy]);

  const caption =
    kind === "logo" ? shopName || t("profile.crop.previewLogo") : t("profile.crop.previewPhone");

  return (
    <div className="space-y-3">
      <p className="text-xs text-text-3">{t("profile.crop.help")}</p>
      {loadError ? (
        <p role="alert" className="text-sm text-danger">
          {t("profile.crop.loadFailed")}
        </p>
      ) : null}
      {error ? (
        <p role="alert" data-testid="crop-error" className="text-sm text-danger">
          {error}
        </p>
      ) : null}
      <div
        ref={frameRef}
        role="application"
        tabIndex={0}
        aria-label={t("profile.crop.frameLabel")}
        data-testid="crop-frame"
        className={`relative mx-auto w-full touch-none select-none overflow-hidden rounded-xl border border-border bg-bg-2 focus-visible:outline-none focus-visible:shadow-focusRing ${kind === "logo" && !wideLogo ? "max-w-[280px]" : ""}`}
        style={{ height: frameHeight }}
        onPointerDown={(event) => {
          if (dragRef.current || busy) return;
          event.currentTarget.setPointerCapture?.(event.pointerId);
          dragRef.current = {
            id: event.pointerId,
            x: event.clientX,
            y: event.clientY,
            ox: state.x,
            oy: state.y,
          };
        }}
        onPointerMove={(event) => {
          const d = dragRef.current;
          if (d && d.id === event.pointerId)
            update({ x: d.ox + event.clientX - d.x, y: d.oy + event.clientY - d.y });
        }}
        onPointerUp={(event) => {
          if (dragRef.current?.id === event.pointerId) dragRef.current = null;
        }}
        onPointerCancel={(event) => {
          if (dragRef.current?.id === event.pointerId) dragRef.current = null;
        }}
        onKeyDown={(event) => {
          if (event.key === "ArrowLeft") update({ x: state.x - NUDGE });
          else if (event.key === "ArrowRight") update({ x: state.x + NUDGE });
          else if (event.key === "ArrowUp") update({ y: state.y - NUDGE });
          else if (event.key === "ArrowDown") update({ y: state.y + NUDGE });
          else if (event.key === "+" || event.key === "=")
            update({ zoom: Math.min(MAX_ZOOM, state.zoom + 0.1) });
          else if (event.key === "-") update({ zoom: Math.max(1, state.zoom - 0.1) });
          else return;
          event.preventDefault();
        }}
      >
        {source && geometry ? (
          <img
            src={source.url}
            alt=""
            draggable={false}
            data-testid="crop-image"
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
            // Height keeps the middle 42%: the narrowest band (the desktop banner) shows only that much.
            className="pointer-events-none absolute inset-y-[29%] left-[20%] right-[20%] rounded-md border-2 border-dashed border-white/90 shadow-[0_0_0_1px_rgba(0,0,0,0.35)]"
          >
            <span className="absolute left-1 top-1 rounded bg-black/60 px-1 text-xs font-semibold text-white">
              {t("profile.cover.safeZone")}
            </span>
          </div>
        ) : (
          <div
            aria-hidden
            className={`pointer-events-none absolute inset-0 border-2 border-dashed border-white/90 shadow-[0_0_0_1px_rgba(0,0,0,0.35)] ${wideLogo ? "rounded-xl" : "rounded-full"}`}
          />
        )}
      </div>
      <label className="flex items-center gap-3 text-sm text-text-2">
        <span className="shrink-0">{t("profile.crop.zoom")}</span>
        <input
          type="range"
          min={1}
          max={MAX_ZOOM}
          step={0.01}
          value={state.zoom}
          aria-label={t("profile.crop.zoom")}
          data-testid="crop-zoom"
          className="min-h-11 w-full"
          onChange={(event) => update({ zoom: Number(event.target.value) })}
          onKeyDown={(event) => {
            // Enter on the slider must not submit the profile form behind the dialog.
            if (event.key === "Enter") event.preventDefault();
          }}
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
                kind === "logo" && !wideLogo
                  ? "rounded-full border border-border"
                  : "rounded border border-border"
              }
              aria-hidden
            />
            <figcaption className="text-xs text-text-3">{caption}</figcaption>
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
          disabled={!source || busy}
          loading={busy}
          loadingLabel={t("profile.crop.saving")}
          data-testid="crop-confirm"
        >
          {t("profile.crop.confirm")}
        </Button>
      </div>
    </div>
  );
}
