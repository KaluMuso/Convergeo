import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("@vergeo/auth/use-session", () => ({
  useSession: () => ({ session: { access_token: "token" }, loading: false }),
}));
vi.mock("../_lib/clips-client", () => ({
  createClipsClient: () => ({ createDraft: vi.fn() }),
}));
vi.mock("../_lib/upload", () => ({
  MAX_CLIP_BYTES: 52_428_800,
  validateFile: () => "too_large" as const,
  validateDuration: () => null,
  readDuration: async () => 10,
  uploadToCloudinary: () => ({ promise: Promise.resolve() }),
}));

vi.mock("next-intl", () => ({
  useTranslations: () => (key: string) => key,
}));

import { ClipComposer } from "./clip-composer";

afterEach(() => {
  cleanup();
});

describe("ClipComposer (P7 / V086)", () => {
  it("surfaces a file validation error without starting upload", async () => {
    render(<ClipComposer />);
    const input = screen.getByTestId("clips-file-input");
    const file = new File(["x"], "clip.mp4", { type: "video/mp4" });
    fireEvent.change(input, { target: { files: [file] } });
    expect(await screen.findByTestId("clips-error-message")).toHaveTextContent(
      "clips.errors.tooLarge",
    );
    expect(screen.queryByTestId("clips-progress")).toBeNull();
  });

  it("uses a full-width tap target for submit on narrow viewports", () => {
    render(<ClipComposer />);
    const submit = screen.getByTestId("clips-submit");
    expect(submit.className).toMatch(/min-h-11/);
    expect(submit.className).toMatch(/w-full/);
  });
});
