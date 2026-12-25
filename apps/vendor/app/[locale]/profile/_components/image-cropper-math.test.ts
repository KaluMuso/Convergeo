import { describe, expect, it } from "vitest";

import { clampOffset, cropGeometry } from "./image-cropper-math";

const frame = { width: 300, height: 128.57 };
const base = {
  imageWidth: 2000,
  imageHeight: 1000,
  frameWidth: frame.width,
  frameHeight: frame.height,
  letterbox: false,
};

describe("cropGeometry", () => {
  it("fills the frame at zoom 1 for banners and centres the image", () => {
    const g = cropGeometry({ ...base, state: { zoom: 1, x: 0, y: 0 } });
    expect(g.drawWidth).toBeGreaterThanOrEqual(frame.width);
    expect(g.drawHeight).toBeGreaterThanOrEqual(frame.height);
    expect(g.drawX).toBeCloseTo((frame.width - g.drawWidth) / 2);
  });

  it("scales with zoom and never goes below fill", () => {
    const one = cropGeometry({ ...base, state: { zoom: 1, x: 0, y: 0 } });
    const three = cropGeometry({ ...base, state: { zoom: 3, x: 0, y: 0 } });
    const below = cropGeometry({ ...base, state: { zoom: 0.2, x: 0, y: 0 } });
    expect(three.scale).toBeCloseTo(one.scale * 3);
    expect(below.scale).toBeCloseTo(one.scale);
  });

  it("lets a logo show the whole picture (letterbox) at zoom 1", () => {
    const g = cropGeometry({
      imageWidth: 800,
      imageHeight: 400,
      frameWidth: 200,
      frameHeight: 200,
      letterbox: true,
      state: { zoom: 1, x: 0, y: 0 },
    });
    expect(g.drawWidth).toBeCloseTo(200);
    expect(g.drawHeight).toBeCloseTo(100);
  });
});

describe("clampOffset", () => {
  it("keeps the picture covering the frame when panned too far", () => {
    const state = { zoom: 2, x: 9999, y: -9999 };
    const g = cropGeometry({ ...base, state });
    const { x, y } = clampOffset(g, state, frame);
    const moved = cropGeometry({ ...base, state: { ...state, x, y } });
    expect(moved.drawX).toBeLessThanOrEqual(0);
    expect(moved.drawX + moved.drawWidth).toBeGreaterThanOrEqual(frame.width - 0.001);
    expect(moved.drawY).toBeLessThanOrEqual(0);
    expect(moved.drawY + moved.drawHeight).toBeGreaterThanOrEqual(frame.height - 0.001);
  });

  it("keeps a smaller-than-frame picture centred", () => {
    const state = { zoom: 1, x: 50, y: 50 };
    const g = cropGeometry({
      imageWidth: 800,
      imageHeight: 400,
      frameWidth: 200,
      frameHeight: 200,
      letterbox: true,
      state,
    });
    expect(clampOffset(g, state, { width: 200, height: 200 })).toEqual({ x: 0, y: 0 });
  });
});
