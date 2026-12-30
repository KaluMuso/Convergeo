// @vitest-environment jsdom
import { describe, expect, it } from "vitest";

import { resolvePhotoFocusAfterRemoval } from "./image-manager";

const photos = [
  { id: "img-a", cloudinary_public_id: "a", position: 1 },
  { id: "img-b", cloudinary_public_id: "b", position: 2 },
  { id: "img-c", cloudinary_public_id: "c", position: 3 },
];

describe("resolvePhotoFocusAfterRemoval", () => {
  it("focuses a remaining photo after a removal", () => {
    expect(resolvePhotoFocusAfterRemoval(photos, 1)).toEqual({
      kind: "button",
      imageId: "img-c",
      action: "move_up",
    });
  });

  it("targets upload when the last photo is removed", () => {
    expect(resolvePhotoFocusAfterRemoval([photos[0]], 0)).toEqual({ kind: "upload" });
  });
});
