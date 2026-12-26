import { render } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { MotionReady } from "./motion-ready";

describe("MotionReady", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    Reflect.deleteProperty(document, "getAnimations");
    document.documentElement.classList.remove("motion-ready");
  });

  it("finishes the entrances it starts on content that is already on screen", () => {
    const page = { animationName: "page-in", finish: vi.fn() };
    const fade = { animationName: "v-fade-in", finish: vi.fn() };
    // An endless shimmer cannot be finished: finish() throws on it in a browser.
    const shimmer = { animationName: "v-shimmer-slide", finish: vi.fn() };
    let classWhenAsked = false;
    document.getAnimations = () => {
      classWhenAsked = document.documentElement.classList.contains("motion-ready");
      return [page, fade, shimmer] as unknown as Animation[];
    };
    vi.stubGlobal("requestAnimationFrame", (run: FrameRequestCallback) => {
      run(0);
      return 1;
    });

    render(<MotionReady />);

    expect(classWhenAsked).toBe(true);
    expect(page.finish).toHaveBeenCalledOnce();
    expect(fade.finish).toHaveBeenCalledOnce();
    expect(shimmer.finish).not.toHaveBeenCalled();
  });
});
