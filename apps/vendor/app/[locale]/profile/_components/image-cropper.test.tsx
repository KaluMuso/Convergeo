// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, describe, expect, it, vi } from "vitest";

import vendorMessages from "../../../../../../packages/i18n/messages/en/vendor.json";

import { ImageCropper } from "./image-cropper";

function renderCropper(
  kind: "cover" | "logo",
  handlers = { onCancel: vi.fn(), onConfirm: vi.fn() },
) {
  render(
    <NextIntlClientProvider locale="en" messages={{ vendor: vendorMessages }}>
      <ImageCropper
        file={new File(["x"], "pic.png", { type: "image/png" })}
        kind={kind}
        shopName="Demo Shop"
        {...handlers}
      />
    </NextIntlClientProvider>,
  );
  return handlers;
}

describe("ImageCropper", () => {
  afterEach(() => cleanup());

  it("shows the safe area guide, zoom and phone and desktop previews for a cover", () => {
    renderCropper("cover");
    expect(screen.getByRole("dialog", { name: "Adjust your cover" })).toBeInTheDocument();
    expect(screen.getByTestId("crop-safe-zone")).toBeInTheDocument();
    expect(screen.getByTestId("crop-zoom")).toBeInTheDocument();
    expect(screen.getByTestId("crop-preview-phone")).toBeInTheDocument();
    expect(screen.getByTestId("crop-preview-desktop")).toBeInTheDocument();
  });

  it("has no safe zone box or desktop band for a logo", () => {
    renderCropper("logo");
    expect(screen.getByRole("dialog", { name: "Adjust your logo" })).toBeInTheDocument();
    expect(screen.queryByTestId("crop-safe-zone")).toBeNull();
    expect(screen.queryByTestId("crop-preview-desktop")).toBeNull();
  });

  it("cannot be confirmed before the picture has loaded, and cancel works", async () => {
    const { onCancel, onConfirm } = renderCropper("cover");
    expect(screen.getByTestId("crop-confirm")).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(onCancel).toHaveBeenCalledTimes(1);
    expect(onConfirm).not.toHaveBeenCalled();
  });
});
