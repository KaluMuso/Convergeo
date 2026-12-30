// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("../../../../../../packages/ui/src/media/cloudinary-image", () => ({
  CloudinaryImage: () => null,
}));

vi.mock("../../../../../../packages/ui/src/media/upload-dropzone", () => ({
  UploadDropzone: () => null,
}));

vi.mock("next-intl", () => ({
  useTranslations: () => (key: string, values?: Record<string, unknown>) => {
    if (key === "listings.images.position_label" && values && "position" in values) {
      return `Photo ${String(values.position)}`;
    }
    if (key === "listings.images.cover_badge") {
      return "Main photo";
    }
    return key;
  },
}));

vi.mock("../new/_lib/ai-media-client", () => ({
  createAiMediaClient: () => ({
    aiMediaFeatures: vi.fn(async () => ({ ai_illustration: false })),
  }),
}));

vi.mock("./illustration-panel", () => ({
  IllustrationPanel: () => null,
}));

vi.mock("./listing-photo-guidance", () => ({
  ListingPhotoGuidance: () => null,
}));

import { ImageManager } from "./image-manager";

const images = [
  { id: "img-main", cloudinary_public_id: "main", position: 1 },
  { id: "img-second", cloudinary_public_id: "second", position: 2 },
];

describe("ImageManager photo button labels", () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("states which photo each toolbar button affects", () => {
    render(
      <ImageManager
        listingId="list-5501"
        images={images}
        getToken={() => "token"}
        minimumImages={0}
      />,
    );

    expect(
      screen.getByRole("button", { name: "listings.images.move_up, Main photo" }),
    ).toHaveAttribute("data-photo-action", "img-main:move_up");
    expect(screen.getByRole("button", { name: "listings.images.remove, Photo 2" })).toHaveAttribute(
      "data-photo-action",
      "img-second:remove",
    );
  });
});
