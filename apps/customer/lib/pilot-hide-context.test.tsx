// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { DEFAULT_PILOT_HIDE_CONFIG } from "./pilot-hide-config";
import { PilotHideProvider, usePilotHideConfig } from "./pilot-hide-context";

function Probe({ field }: { field: keyof typeof DEFAULT_PILOT_HIDE_CONFIG }) {
  const config = usePilotHideConfig();
  return <span data-testid="probe">{config[field] ? "on" : "off"}</span>;
}

afterEach(() => cleanup());

describe("PilotHideProvider", () => {
  it("passes wishlist and ask flags to consumers", () => {
    render(
      <PilotHideProvider
        value={{
          ...DEFAULT_PILOT_HIDE_CONFIG,
          wishlist: false,
          askVergeo: false,
        }}
      >
        <Probe field="wishlist" />
        <Probe field="askVergeo" />
      </PilotHideProvider>,
    );
    const probes = screen.getAllByTestId("probe");
    expect(probes[0]).toHaveTextContent("off");
    expect(probes[1]).toHaveTextContent("off");
  });
});

it("refreshes enabled wishlists on same-page session changes and unsubscribes", async () => {
  const view = render(
    <PilotHideProvider value={{ ...DEFAULT_PILOT_HIDE_CONFIG, wishlist: true }}>
      <Probe field="wishlist" />
    </PilotHideProvider>,
  );
  await waitFor(() => expect(watch).toHaveBeenCalledOnce());
  view.unmount();
  expect(stop).toHaveBeenCalledOnce();
});
const { watch, stop } = vi.hoisted(() => {
  const stop = vi.fn();
  return { watch: vi.fn(() => stop), stop };
});
vi.mock("./engagement-api", () => ({
  watchWishlistSession: watch,
  syncWishlistWithServer: vi.fn(),
}));
