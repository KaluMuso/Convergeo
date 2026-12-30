// @vitest-environment jsdom
import { describe, expect, it } from "vitest";

import { resolvePhotoFocusAfterRemoval, resolveUsablePhotoButtonFocus } from "./image-manager";

const photos = [
  { id: "img-a", cloudinary_public_id: "a", position: 1 },
  { id: "img-b", cloudinary_public_id: "b", position: 2 },
  { id: "img-c", cloudinary_public_id: "c", position: 3 },
];

describe("resolvePhotoFocusAfterRemoval", () => {
  it("focuses move down after removing the first photo", () => {
    expect(resolvePhotoFocusAfterRemoval(photos, 0)).toEqual({
      kind: "button",
      imageId: "img-b",
      action: "move_down",
    });
  });

  it("focuses move up after removing the last photo", () => {
    expect(resolvePhotoFocusAfterRemoval(photos, 2)).toEqual({
      kind: "button",
      imageId: "img-b",
      action: "move_up",
    });
  });

  it("focuses move up after removing a middle photo", () => {
    expect(resolvePhotoFocusAfterRemoval(photos, 1)).toEqual({
      kind: "button",
      imageId: "img-c",
      action: "move_up",
    });
  });

  it("targets upload when the last photo is removed", () => {
    expect(resolvePhotoFocusAfterRemoval(photos.slice(0, 1), 0)).toEqual({ kind: "upload" });
  });
});

describe("resolveUsablePhotoButtonFocus", () => {
  it("uses move down when move up is unavailable at the first slot", () => {
    expect(resolveUsablePhotoButtonFocus("img-a", 0, 3, "move_up")).toEqual({
      kind: "button",
      imageId: "img-a",
      action: "move_down",
    });
  });

  it("uses move up when move down is unavailable at the last slot", () => {
    expect(resolveUsablePhotoButtonFocus("img-c", 2, 3, "move_down")).toEqual({
      kind: "button",
      imageId: "img-c",
      action: "move_up",
    });
  });

  it("uses move down after set cover when set cover is no longer shown", () => {
    expect(resolveUsablePhotoButtonFocus("img-b", 0, 3, "set_cover", 0)).toEqual({
      kind: "button",
      imageId: "img-b",
      action: "move_down",
    });
  });

  it("does not target remove when the list is at the minimum image count", () => {
    expect(resolveUsablePhotoButtonFocus("img-a", 0, 2, "move_up", 2)).toEqual({
      kind: "button",
      imageId: "img-a",
      action: "move_down",
    });
  });

  it("targets upload when no toolbar action is available on the only photo at minimum", () => {
    expect(resolveUsablePhotoButtonFocus("img-a", 0, 1, "move_up", 1)).toEqual({
      kind: "upload",
    });
  });
});

describe("resolvePhotoFocusAfterRemoval at minimum", () => {
  const twoAtMinimum = photos.slice(0, 2);

  it("does not target remove after a removal that leaves the minimum count", () => {
    expect(resolvePhotoFocusAfterRemoval(photos, 2, 2)).toEqual({
      kind: "button",
      imageId: "img-b",
      action: "move_up",
    });
  });

  it("targets upload when the last removable photo is removed at minimum one", () => {
    expect(resolvePhotoFocusAfterRemoval(twoAtMinimum, 1, 1)).toEqual({ kind: "upload" });
  });
});
