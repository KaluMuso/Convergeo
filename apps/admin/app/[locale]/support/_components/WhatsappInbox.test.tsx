// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { WhatsappInbox } from "./WhatsappInbox";

const mocks = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("next-intl", () => ({ useTranslations: (ns: string) => (key: string) => `${ns}.${key}` }));
vi.mock("./api", () => ({ supportApi: { request: mocks.request } }));
Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

let root: ReturnType<typeof createRoot>;
let host: HTMLDivElement;

beforeEach(() => {
  mocks.request.mockReset();
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
});
afterEach(() => {
  act(() => root.unmount());
  document.body.innerHTML = "";
});

describe("WhatsappInbox", () => {
  it("shows empty state when there are no conversations", async () => {
    mocks.request.mockImplementation(async (path: string) => {
      if (String(path).includes("conversations")) return [];
      return [];
    });
    await act(async () => root.render(<WhatsappInbox />));
    await vi.waitFor(() =>
      expect(host.querySelector('[data-testid="wa-inbox-empty"]')).toBeTruthy(),
    );
  });
});
