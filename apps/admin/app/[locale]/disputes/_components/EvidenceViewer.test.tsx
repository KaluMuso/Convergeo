// @vitest-environment jsdom
import React, { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";

import { EvidenceViewer } from "./EvidenceViewer";

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

vi.mock("next-intl", () => ({
  useTranslations: () => (key: string) => key,
  useLocale: () => "en",
}));

let root: Root | null = null;
let host: HTMLDivElement | null = null;

afterEach(() => {
  act(() => root?.unmount());
  host?.remove();
  root = null;
  host = null;
});

describe("EvidenceViewer", () => {
  it("describes a photo by its file name, never its storage path", () => {
    host = document.createElement("div");
    document.body.append(host);
    root = createRoot(host);
    act(() => {
      root?.render(
        <EvidenceViewer
          evidenceAvailable
          evidence={[
            {
              side: "customer",
              path: "disputes/abc-123/photo.jpg",
              signed_url: "https://example.test/x",
              expires_at: null,
            } as never,
          ]}
        />,
      );
    });
    const img = host.querySelector("img");
    expect(img?.getAttribute("alt")).toBe("photo.jpg");
  });
});
