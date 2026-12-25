// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import catalogMessages from "../../../../../../../packages/i18n/messages/en/catalog.json";

import { PdpGallery } from "./gallery";

afterEach(() => {
  cleanup();
});

beforeAll(() => {
  Object.defineProperty(window, "matchMedia", {
    writable: true,
    value: (query: string) => ({
      matches: false,
      media: query,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    }),
  });
});

/** Same props the /l/[id] and /supplies/[id] pages pass (no full-screen viewer labels). */
function renderStandaloneGallery() {
  return render(
    <NextIntlClientProvider locale="en" messages={{ catalog: catalogMessages }}>
      <PdpGallery
        images={[
          { publicId: "listings/v1/real-photo", alt: "Photo" },
          { publicId: "listings/v1/illustration/ai_abc_1", alt: "Drawing" },
        ]}
        emptyLabel="No images"
        previousLabel="Previous image"
        nextLabel="Next image"
        indicatorLabel={(current, total) => `Image ${current} of ${total}`}
      />
    </NextIntlClientProvider>,
  );
}

describe("standalone listing gallery (/l and /supplies)", () => {
  it("labels an illustration in the main image and the thumbnail strip", async () => {
    renderStandaloneGallery();

    expect(
      screen.queryByTestId("pdp-gallery-illustration-label"),
    ).not.toBeInTheDocument();
    expect(
      await screen.findByTestId("gallery-thumb-illustration-1"),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Next image" }));
    expect(
      screen.getByTestId("pdp-gallery-illustration-label"),
    ).toHaveTextContent("Illustration, not the actual product");
  });
});
