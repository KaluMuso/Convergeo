/** Pure crop maths for the banner and logo cropper (no DOM except `renderCrop`). */

export type CropState = {
  /** 1 = the smallest size that fills the frame (or fits whole, for logos). Up to 4x. */
  zoom: number;
  /** Pan in frame pixels from centred. */
  x: number;
  y: number;
};

export type CropGeometry = {
  scale: number;
  drawWidth: number;
  drawHeight: number;
  /** Top-left of the drawn image inside the frame, in frame pixels. */
  drawX: number;
  drawY: number;
};

type GeometryInput = {
  imageWidth: number;
  imageHeight: number;
  frameWidth: number;
  frameHeight: number;
  state: CropState;
  /** Logos may zoom out until the whole image is visible; banners always fill the frame. */
  letterbox: boolean;
};

export function cropGeometry(input: GeometryInput): CropGeometry {
  const { imageWidth, imageHeight, frameWidth, frameHeight, state, letterbox } = input;
  const fill = Math.max(frameWidth / imageWidth, frameHeight / imageHeight);
  const fit = Math.min(frameWidth / imageWidth, frameHeight / imageHeight);
  const base = letterbox ? fit : fill;
  const scale = base * Math.max(1, state.zoom);
  const drawWidth = imageWidth * scale;
  const drawHeight = imageHeight * scale;
  return {
    scale,
    drawWidth,
    drawHeight,
    drawX: (frameWidth - drawWidth) / 2 + state.x,
    drawY: (frameHeight - drawHeight) / 2 + state.y,
  };
}

function clampAxis(frame: number, draw: number, offset: number): number {
  if (draw <= frame) return 0; // smaller than the frame: stay centred
  const max = (draw - frame) / 2;
  return Math.min(max, Math.max(-max, offset));
}

/** Keep the image covering the frame (or centred when it is smaller, for logos). */
export function clampOffset(
  geometry: CropGeometry,
  state: CropState,
  frame: { width: number; height: number },
): { x: number; y: number } {
  return {
    x: clampAxis(frame.width, geometry.drawWidth, state.x),
    y: clampAxis(frame.height, geometry.drawHeight, state.y),
  };
}

type RenderOptions = { round?: boolean; background?: string };

/** Draw the framed crop into `canvas` at its own size (preview or final output). */
export function renderCrop(
  canvas: HTMLCanvasElement,
  image: CanvasImageSource,
  geometry: CropGeometry,
  frame: { width: number; height: number },
  options: RenderOptions = {},
): void {
  const context = canvas.getContext("2d");
  if (!context) return;
  const k = canvas.width / frame.width;
  context.clearRect(0, 0, canvas.width, canvas.height);
  if (options.background) {
    context.fillStyle = options.background;
    context.fillRect(0, 0, canvas.width, canvas.height);
  }
  if (options.round) {
    context.save();
    context.beginPath();
    context.arc(canvas.width / 2, canvas.height / 2, canvas.width / 2, 0, Math.PI * 2);
    context.clip();
  }
  context.drawImage(
    image,
    geometry.drawX * k,
    geometry.drawY * k,
    geometry.drawWidth * k,
    geometry.drawHeight * k,
  );
  if (options.round) context.restore();
}
