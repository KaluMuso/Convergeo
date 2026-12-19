// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { logoInitials, logoShapeForAspect, VendorLogo } from "./vendor-logo";

afterEach(cleanup);

describe("logoShapeForAspect", () => {
  it("uses a rounded rectangle only above 1.5:1", () => {
    expect(logoShapeForAspect(300, 100)).toBe("wide");
    expect(logoShapeForAspect(151, 100)).toBe("wide");
    expect(logoShapeForAspect(150, 100)).toBe("round");
    expect(logoShapeForAspect(100, 100)).toBe("round");
    expect(logoShapeForAspect(60, 200)).toBe("round");
    expect(logoShapeForAspect(0, 0)).toBe("round");
  });
});

describe("logoInitials", () => {
  it("uses up to two initials and handles empty names", () => {
    expect(logoInitials("Vergeo Gadgets")).toBe("VG");
    expect(logoInitials("kalumba")).toBe("K");
    expect(logoInitials("  ")).toBe("?");
  });
});

describe("VendorLogo", () => {
  const src = "https://res.cloudinary.com/demo/image/upload/v1/logo.png";

  it("delivers c_pad,b_auto (never a crop) and fits inside with padding", () => {
    const { container } = render(<VendorLogo src={src} name="Shop" />);
    const img = container.querySelector("img");
    expect(img).not.toBeNull();
    expect(img?.style.objectFit).toBe("contain");
    expect(img?.style.padding).not.toBe("");
    expect(img?.getAttribute("src")).toContain("c_pad,b_auto,ar_1:1");
    expect(img?.getAttribute("src")).not.toContain("c_fill");
  });

  it("probes the aspect, then uses a rounded rectangle for wide logos and the circle for tall", async () => {
    const dims = { w: 400, h: 100 };
    class FakeImage {
      naturalWidth = 0;
      naturalHeight = 0;
      onload: (() => void) | null = null;
      set src(_v: string) {
        this.naturalWidth = dims.w;
        this.naturalHeight = dims.h;
        queueMicrotask(() => this.onload?.());
      }
    }
    vi.stubGlobal("Image", FakeImage);
    const { container } = render(<VendorLogo src={src} name="Shop" size={56} />);
    const frame = container.firstElementChild as HTMLElement;
    expect(frame.dataset.logoShape).toBe("round");
    await waitFor(() => expect(frame.dataset.logoShape).toBe("wide"));
    expect(frame.style.borderRadius).not.toBe("50%");
    expect(parseInt(frame.style.width, 10)).toBeGreaterThan(56);
    expect(container.querySelector("img")?.getAttribute("src")).toContain("c_pad,b_auto,ar_7:4");
    cleanup();
    dims.w = 80;
    dims.h = 200;
    const tall = render(<VendorLogo src={src} name="Shop" size={56} />);
    await new Promise((resolve) => setTimeout(resolve, 10));
    expect((tall.container.firstElementChild as HTMLElement).dataset.logoShape).toBe("round");
    vi.unstubAllGlobals();
  });

  it("shows initials on a token colour with no logo or a broken one", () => {
    const { container, rerender } = render(<VendorLogo src={null} name="Zed Mart" />);
    const frame = container.firstElementChild as HTMLElement;
    expect(container.querySelector("img")).toBeNull();
    expect(frame.textContent).toBe("ZM");
    expect(frame.style.background).toContain("var(--primary-tint)");
    rerender(<VendorLogo src={src} name="Zed Mart" />);
    fireEvent.error(container.querySelector("img") as HTMLImageElement);
    expect(container.firstElementChild?.textContent).toBe("ZM");
  });
});
