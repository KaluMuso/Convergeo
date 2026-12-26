// @vitest-environment jsdom
import { createRequire } from "node:module";

import { afterEach, describe, expect, it } from "vitest";

// The App Router renders with Next's own copy of React, not the `react` package.
const load = createRequire(import.meta.url);
const React = load("next/dist/compiled/react") as typeof import("react");
const { hydrateRoot } = load(
  "next/dist/compiled/react-dom/client",
) as typeof import("react-dom/client");

/** A child that is not ready on first read, as server payload chunks can be. */
function lateChild(child: unknown) {
  const chunk = { status: "pending", then: () => undefined };
  let asked = false;
  return {
    $$typeof: Symbol.for("react.lazy"),
    _payload: chunk,
    _init: () => {
      if (chunk.status === "fulfilled") return child;
      if (!asked) {
        asked = true;
        // Arrives just after React first asks, before it retries in place.
        queueMicrotask(() => {
          chunk.status = "fulfilled";
        });
      }
      throw chunk;
    },
  };
}

describe("Next's React while the page takes over server HTML", () => {
  afterEach(() => {
    document.body.innerHTML = "";
  });

  it("keeps the server's elements when a child arrives late", async () => {
    const container = document.createElement("div");
    container.innerHTML = "<section><span>first</span></section>";
    document.body.append(container);
    const serverSpan = container.querySelector("span");
    const errors: unknown[] = [];

    const tree = React.createElement(
      "section",
      null,
      lateChild(React.createElement("span", null, "first")) as never,
    );
    // Next starts hydration in a transition; only then does React retry in place.
    let root!: ReturnType<typeof hydrateRoot>;
    React.startTransition(() => {
      root = hydrateRoot(container, tree, {
        onRecoverableError: (error) => errors.push(error),
      });
    });
    await new Promise((resolve) => setTimeout(resolve, 200));

    expect(errors).toEqual([]);
    expect(container.querySelector("span")).toBe(serverSpan);
    root.unmount();
  });
});
