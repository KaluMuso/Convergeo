// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

const request = vi.fn();

vi.mock("@vergeo/config", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@vergeo/config")>();
  return {
    ...actual,
    createApiClient: () => ({ request }),
  };
});

vi.mock("../new/_lib/ai-media-client", () => ({
  createAiMediaClient: () => ({ aiMediaFeatures: async () => ({}) }),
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

vi.mock("../../../../../../packages/ui/src/media/cloudinary-image", () => ({
  CloudinaryImage: () => null,
}));

vi.mock("../../../../../../packages/ui/src/media/upload-dropzone", () => ({
  UploadDropzone: () => (
    <div data-testid="upload-dropzone">
      <button type="button">listings.images.browse_label</button>
    </div>
  ),
}));

vi.mock("./illustration-panel", () => ({
  IllustrationPanel: () => null,
}));

vi.mock("./listing-photo-guidance", () => ({
  ListingPhotoGuidance: () => null,
}));

import { ImageManager } from "./image-manager";

const threePhotos = [
  { id: "img-a", cloudinary_public_id: "a", position: 1 },
  { id: "img-b", cloudinary_public_id: "b", position: 2 },
  { id: "img-c", cloudinary_public_id: "c", position: 3 },
];

function focusedIsEnabled(): boolean {
  const el = document.activeElement;
  return el instanceof HTMLButtonElement && !el.disabled;
}

function photoButton(id: string, action: string) {
  return document.querySelector<HTMLButtonElement>(`[data-photo-action="${id}:${action}"]`);
}

afterEach(() => {
  cleanup();
  request.mockReset();
});

describe("ImageManager photo focus after remove or move", () => {
  it("focuses a usable control after removing the first photo", async () => {
    const user = userEvent.setup();
    request.mockResolvedValueOnce(undefined);

    render(
      <ImageManager
        listingId="list-5501"
        images={threePhotos}
        getToken={() => "token"}
        minimumImages={0}
      />,
    );

    await user.click(screen.getByRole("button", { name: /remove, Main photo/ }));

    await waitFor(() => {
      expect(focusedIsEnabled()).toBe(true);
    });
    expect(photoButton("img-b", "move_down")).toHaveFocus();
  });

  it("focuses a usable control after removing the last photo", async () => {
    const user = userEvent.setup();
    request.mockResolvedValueOnce(undefined);

    render(
      <ImageManager
        listingId="list-5501"
        images={threePhotos}
        getToken={() => "token"}
        minimumImages={0}
      />,
    );

    await user.click(screen.getByRole("button", { name: /remove, Photo 3/ }));

    await waitFor(() => {
      expect(focusedIsEnabled()).toBe(true);
    });
    expect(photoButton("img-b", "move_up")).toHaveFocus();
  });

  it("focuses add photo after removing the only photo", async () => {
    const user = userEvent.setup();
    request.mockResolvedValueOnce(undefined);

    render(
      <ImageManager
        listingId="list-5501"
        images={threePhotos.slice(0, 1)}
        getToken={() => "token"}
        minimumImages={0}
      />,
    );

    await user.click(screen.getByRole("button", { name: /remove, Main photo/ }));

    await waitFor(() => {
      expect(focusedIsEnabled()).toBe(true);
    });
    expect(
      document.querySelector('[data-testid="upload-dropzone"] button[type="button"]'),
    ).toHaveFocus();
  });

  it("focuses a usable control after moving a photo to the first slot", async () => {
    const user = userEvent.setup();
    request.mockResolvedValueOnce([
      { id: "img-b", cloudinary_public_id: "b", position: 1 },
      { id: "img-a", cloudinary_public_id: "a", position: 2 },
      { id: "img-c", cloudinary_public_id: "c", position: 3 },
    ]);

    render(
      <ImageManager
        listingId="list-5501"
        images={threePhotos}
        getToken={() => "token"}
        minimumImages={0}
      />,
    );

    const moveUp = photoButton("img-b", "move_up");
    expect(moveUp).toBeTruthy();
    await user.click(moveUp!);

    await waitFor(() => {
      expect(focusedIsEnabled()).toBe(true);
    });
    expect(photoButton("img-b", "move_down")).toHaveFocus();
  });

  it("focuses a usable control after moving a photo to the last slot", async () => {
    const user = userEvent.setup();
    request.mockResolvedValueOnce([
      { id: "img-a", cloudinary_public_id: "a", position: 1 },
      { id: "img-c", cloudinary_public_id: "c", position: 2 },
      { id: "img-b", cloudinary_public_id: "b", position: 3 },
    ]);

    render(
      <ImageManager
        listingId="list-5501"
        images={threePhotos}
        getToken={() => "token"}
        minimumImages={0}
      />,
    );

    const moveDown = photoButton("img-b", "move_down");
    expect(moveDown).toBeTruthy();
    await user.click(moveDown!);

    await waitFor(() => {
      expect(focusedIsEnabled()).toBe(true);
    });
    expect(photoButton("img-b", "move_up")).toHaveFocus();
  });

  it("focuses a usable control after set as cover", async () => {
    const user = userEvent.setup();
    request.mockResolvedValueOnce([
      { id: "img-b", cloudinary_public_id: "b", position: 1 },
      { id: "img-a", cloudinary_public_id: "a", position: 2 },
      { id: "img-c", cloudinary_public_id: "c", position: 3 },
    ]);

    render(
      <ImageManager
        listingId="list-5501"
        images={threePhotos}
        getToken={() => "token"}
        minimumImages={0}
      />,
    );

    await user.click(screen.getByRole("button", { name: /set_cover, Photo 2/ }));

    await waitFor(() => {
      expect(focusedIsEnabled()).toBe(true);
    });
    expect(photoButton("img-b", "move_down")).toHaveFocus();
  });

  it("focuses a usable control when removal leaves only the minimum photos", async () => {
    const user = userEvent.setup();
    request.mockResolvedValueOnce(undefined);

    render(
      <ImageManager
        listingId="list-5501"
        images={threePhotos}
        getToken={() => "token"}
        minimumImages={2}
      />,
    );

    await user.click(screen.getByRole("button", { name: /remove, Photo 3/ }));

    await waitFor(() => {
      expect(focusedIsEnabled()).toBe(true);
    });
    expect(photoButton("img-b", "move_up")).toHaveFocus();
    expect(photoButton("img-b", "remove")).toBeDisabled();
  });

  it("focuses add photo when removal at minimum leaves no usable toolbar action", async () => {
    const user = userEvent.setup();
    request.mockResolvedValueOnce(undefined);

    render(
      <ImageManager
        listingId="list-5501"
        images={threePhotos.slice(0, 2)}
        getToken={() => "token"}
        minimumImages={1}
      />,
    );

    await user.click(screen.getByRole("button", { name: /remove, Photo 2/ }));

    await waitFor(() => {
      expect(focusedIsEnabled()).toBe(true);
    });
    expect(
      document.querySelector('[data-testid="upload-dropzone"] button[type="button"]'),
    ).toHaveFocus();
  });
});
