// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, waitFor } from "@testing-library/react";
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
  useTranslations: (namespace: string) => (key: string) => `${namespace}.${key}`,
}));

vi.mock("../../../../../../packages/ui/src/media/cloudinary-image", () => ({
  CloudinaryImage: () => null,
}));

vi.mock("../../../../../../packages/ui/src/media/upload-dropzone", () => ({
  UploadDropzone: ({ onFilesChange }: { onFilesChange: (files: File[]) => void }) => (
    <button
      type="button"
      data-testid="pick-files"
      onClick={() =>
        onFilesChange([new File(["not-an-image"], "sheet.pdf", { type: "application/pdf" })])
      }
    >
      Pick
    </button>
  ),
}));

import { ImageManager } from "./image-manager";

afterEach(() => {
  cleanup();
  request.mockReset();
  vi.unstubAllGlobals();
});

describe("ImageManager client file checks", () => {
  it("surfaces a wrong-type pick without calling the server and offers retry", async () => {
    vi.stubGlobal(
      "createImageBitmap",
      vi.fn(async () => ({
        width: 800,
        height: 600,
        close: vi.fn(),
      })),
    );

    render(<ImageManager listingId="listing-synthetic" images={[]} getToken={() => "token"} />);
    const pick = await waitFor(() => document.querySelector('[data-testid="pick-files"]'));
    pick?.dispatchEvent(new MouseEvent("click", { bubbles: true }));

    const errors = await waitFor(() => {
      const el = document.querySelector('[data-testid="listing-image-upload-errors"]');
      expect(el).not.toBeNull();
      return el;
    });
    expect(errors?.textContent).toContain("sheet.pdf");
    expect(errors?.textContent).toContain("vendor.listings.images.errors.invalid_type");
    expect(request).not.toHaveBeenCalled();
    expect(document.querySelector('[data-testid="retry-upload-button"]')).not.toBeNull();
  });
});
