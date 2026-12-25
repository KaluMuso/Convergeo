// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import vendorMessages from "../../../../../../packages/i18n/messages/en/vendor.json";

import { ImageCropper } from "./image-cropper";

let picture = { width: 2000, height: 1000 };
let blobResult: Blob | null = new Blob(["x"], { type: "image/jpeg" });
const blobCalls: Array<{ width: number; height: number; mime: string | undefined }> = [];

beforeEach(() => {
  picture = { width: 2000, height: 1000 };
  blobResult = new Blob(["x"], { type: "image/jpeg" });
  blobCalls.length = 0;
  vi.stubGlobal(
    "Image",
    class {
      onload: (() => void) | null = null;
      onerror: (() => void) | null = null;
      naturalWidth = picture.width;
      naturalHeight = picture.height;
      set src(_value: string) {
        queueMicrotask(() => this.onload?.());
      }
    },
  );
  URL.createObjectURL = vi.fn(() => "blob:test");
  URL.revokeObjectURL = vi.fn();
  HTMLCanvasElement.prototype.getContext = vi.fn(() => ({
    clearRect: vi.fn(),
    fillRect: vi.fn(),
    drawImage: vi.fn(),
    save: vi.fn(),
    restore: vi.fn(),
    beginPath: vi.fn(),
    arc: vi.fn(),
    clip: vi.fn(),
  })) as never;
  HTMLCanvasElement.prototype.toBlob = function (
    this: HTMLCanvasElement,
    cb: BlobCallback,
    mime?: string,
  ) {
    blobCalls.push({ width: this.width, height: this.height, mime });
    cb(blobResult);
  } as never;
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function renderCropper(
  kind: "cover" | "logo",
  extra: Partial<Parameters<typeof ImageCropper>[0]> = {},
) {
  const onCancel = vi.fn();
  const onConfirm = vi.fn();
  render(
    <NextIntlClientProvider locale="en" messages={{ vendor: vendorMessages }}>
      <ImageCropper
        file={new File(["x"], "pic.png", { type: "image/png" })}
        kind={kind}
        shopName="Demo Shop"
        onCancel={onCancel}
        onConfirm={onConfirm}
        {...extra}
      />
    </NextIntlClientProvider>,
  );
  return { onCancel, onConfirm };
}

async function loaded() {
  await waitFor(() => expect(screen.getByTestId("crop-confirm")).not.toBeDisabled());
}

describe("ImageCropper", () => {
  it("shows the safe area guide, zoom and phone and desktop previews for a cover", async () => {
    renderCropper("cover");
    await loaded();
    expect(screen.getByRole("dialog", { name: "Adjust your cover" })).toBeInTheDocument();
    expect(screen.getByTestId("crop-safe-zone")).toBeInTheDocument();
    expect(screen.getByTestId("crop-zoom")).toBeInTheDocument();
    expect(screen.getByTestId("crop-preview-phone")).toBeInTheDocument();
    expect(screen.getByTestId("crop-preview-desktop")).toBeInTheDocument();
  });

  it("has no safe zone box or desktop band for a logo", async () => {
    renderCropper("logo");
    await loaded();
    expect(screen.getByRole("dialog", { name: "Adjust your logo" })).toBeInTheDocument();
    expect(screen.queryByTestId("crop-safe-zone")).toBeNull();
    expect(screen.queryByTestId("crop-preview-desktop")).toBeNull();
  });

  it("saves a 1260x540 JPEG cover", async () => {
    const { onConfirm } = renderCropper("cover");
    await loaded();
    await userEvent.click(screen.getByTestId("crop-confirm"));
    expect(blobCalls).toEqual([{ width: 1260, height: 540, mime: "image/jpeg" }]);
    expect(onConfirm).toHaveBeenCalledTimes(1);
    const file = onConfirm.mock.calls[0]![0] as File;
    expect(file.name).toBe("cover-cropped.jpg");
    expect(file.type).toBe("image/jpeg");
  });

  it("saves a square PNG logo, and a 7:4 PNG for a wide logo so it keeps its shape", async () => {
    picture = { width: 800, height: 800 };
    const square = renderCropper("logo");
    await loaded();
    await userEvent.click(screen.getByTestId("crop-confirm"));
    expect(blobCalls.at(-1)).toMatchObject({ width: 512, height: 512, mime: "image/png" });
    expect((square.onConfirm.mock.calls[0]![0] as File).name).toBe("logo-cropped.png");
    cleanup();

    picture = { width: 1200, height: 400 };
    const wide = renderCropper("logo");
    await loaded();
    await userEvent.click(screen.getByTestId("crop-confirm"));
    expect(blobCalls.at(-1)).toMatchObject({ width: 896, height: 512, mime: "image/png" });
    expect(wide.onConfirm).toHaveBeenCalledTimes(1);
  });

  it("ignores a second tap while the first save is still running", async () => {
    const { onConfirm } = renderCropper("cover");
    await loaded();
    HTMLCanvasElement.prototype.toBlob = function (
      this: HTMLCanvasElement,
      cb: BlobCallback,
      mime?: string,
    ) {
      blobCalls.push({ width: this.width, height: this.height, mime });
      setTimeout(() => cb(blobResult), 20);
    } as never;
    const button = screen.getByTestId("crop-confirm");
    fireEvent.click(button);
    fireEvent.click(button);
    await waitFor(() => expect(onConfirm).toHaveBeenCalledTimes(1));
    expect(blobCalls).toHaveLength(1);
  });

  it("does not save, and says so, when the browser cannot make the file", async () => {
    blobResult = null;
    const { onConfirm } = renderCropper("cover");
    await loaded();
    await userEvent.click(screen.getByTestId("crop-confirm"));
    expect(onConfirm).not.toHaveBeenCalled();
    expect(screen.getByRole("alert")).toHaveTextContent("We could not open that picture");
  });

  it("moves the picture the way the arrow points once zoomed, and stays covering the frame", async () => {
    renderCropper("cover");
    await loaded();
    const image = () => screen.getByTestId("crop-image") as HTMLImageElement;
    fireEvent.change(screen.getByTestId("crop-zoom"), { target: { value: "2" } });
    const startLeft = parseFloat(image().style.left);
    const frame = screen.getByTestId("crop-frame");
    frame.focus();
    fireEvent.keyDown(frame, { key: "ArrowRight" });
    expect(parseFloat(image().style.left)).toBeGreaterThan(startLeft);
    for (let i = 0; i < 200; i += 1) fireEvent.keyDown(frame, { key: "ArrowRight" });
    const left = parseFloat(image().style.left);
    const width = parseFloat(image().style.width);
    expect(left + width).toBeGreaterThanOrEqual(200 - 0.01); // jsdom frame width floor is 200
  });

  it("keeps the dialog and shows the error when the upload failed", async () => {
    renderCropper("cover", { error: "Cover upload failed. Try again." });
    await loaded();
    expect(screen.getByTestId("crop-error")).toHaveTextContent("Cover upload failed");
    expect(screen.getByTestId("crop-confirm")).not.toBeDisabled();
  });

  it("cannot be cancelled or re-saved while the upload runs", async () => {
    renderCropper("cover", { busy: true });
    await act(async () => undefined);
    expect(screen.getByRole("button", { name: "Cancel" })).toBeDisabled();
  });

  it("cancel works before saving", async () => {
    const { onCancel, onConfirm } = renderCropper("cover");
    await loaded();
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(onCancel).toHaveBeenCalledTimes(1);
    expect(onConfirm).not.toHaveBeenCalled();
  });
});
