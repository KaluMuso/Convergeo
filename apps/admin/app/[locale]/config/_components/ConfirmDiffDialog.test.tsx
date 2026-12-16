// @vitest-environment jsdom
import React, { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ConfirmDiffDialog } from "./ConfirmDiffDialog";

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });
vi.mock("next-intl", () => ({ useTranslations: () => (key: string) => key }));

let root: Root | undefined;
let container: HTMLDivElement | undefined;

afterEach(async () => {
  await act(async () => root?.unmount());
  container?.remove();
});

describe("ConfirmDiffDialog", () => {
  it("paints the dialog as a frosted overlay surface and keeps its dialog semantics", async () => {
    container = document.createElement("div");
    document.body.append(container);
    root = createRoot(container);
    await act(async () =>
      root?.render(
        <ConfirmDiffDialog
          open
          fromLabel="From"
          toLabel="To"
          fromValue="1"
          toValue="2"
          onCancel={() => undefined}
          onConfirm={async () => undefined}
        />,
      ),
    );
    const dialog = document.body.querySelector('[role="dialog"]')!;
    expect(dialog.getAttribute("aria-modal")).toBe("true");
    expect(dialog.className).toContain("v-glass-scrim");
    const panel = dialog.querySelector(".v-glass--overlay");
    expect(panel).toBeTruthy();
    expect(panel?.className).not.toContain("bg-surface");
  });

  it("uses danger styling on the confirm button and surfaces an error", async () => {
    container = document.createElement("div");
    document.body.append(container);
    root = createRoot(container);
    await act(async () =>
      root?.render(
        <ConfirmDiffDialog
          open
          dangerous
          fromLabel="From"
          toLabel="To"
          fromValue="Disabled"
          toValue="Enabled"
          error="flags.saveError"
          onCancel={() => undefined}
          onConfirm={async () => undefined}
        />,
      ),
    );
    const submit = document.body.querySelector('[data-testid="confirm-diff-submit"]')!;
    expect(submit.className).toContain("bg-danger");
    expect(document.body.querySelector('[data-testid="confirm-diff-error"]')?.textContent).toBe(
      "flags.saveError",
    );
  });
});
