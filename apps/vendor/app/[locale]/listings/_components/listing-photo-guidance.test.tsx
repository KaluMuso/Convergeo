// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ListingPhotoGuidance } from "./listing-photo-guidance";

vi.mock("next-intl", () => ({
  useTranslations: () => (key: string, values?: Record<string, unknown>) =>
    values ? `${key}:${JSON.stringify(values)}` : key,
}));

vi.mock("../../../../../../packages/ui/src/media/cloudinary-image", () => ({
  CloudinaryImage: ({ alt }: { alt: string }) => <img alt={alt} data-testid="example-image" />,
}));

describe("ListingPhotoGuidance", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it("renders tips and dismisses to localStorage", () => {
    render(<ListingPhotoGuidance />);
    expect(screen.getByTestId("listing-photo-guidance")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("listing-photo-guidance-dismiss"));
    expect(screen.queryByTestId("listing-photo-guidance")).not.toBeInTheDocument();
    expect(window.localStorage.getItem("vergeo5.vendor.listing-photo-guidance.dismissed")).toBe(
      "1",
    );
  });
});
