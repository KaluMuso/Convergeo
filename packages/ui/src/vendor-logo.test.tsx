// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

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

  it("fits the whole logo (object-contain, no cover) with padding", () => {
    const { container } = render(<VendorLogo src={src} name="Shop" />);
    const img = container.querySelector("img");
    expect(img).not.toBeNull();
    expect(img?.style.objectFit).toBe("contain");
    expect(img?.style.padding).not.toBe("");
    expect(img?.getAttribute("src")).toContain("c_limit");
    expect(img?.getAttribute("src")).not.toContain("c_fill");
  });

  it("switches to a rounded rectangle for wide logos and stays a circle for tall ones", () => {
    const { container } = render(<VendorLogo src={src} name="Shop" size={56} />);
    const frame = container.firstElementChild as HTMLElement;
    const img = container.querySelector("img") as HTMLImageElement;
    expect(frame.dataset.logoShape).toBe("round");
    expect(frame.style.borderRadius).toBe("50%");
    Object.defineProperty(img, "naturalWidth", { value: 400, configurable: true });
    Object.defineProperty(img, "naturalHeight", { value: 100, configurable: true });
    fireEvent.load(img);
    expect(frame.dataset.logoShape).toBe("wide");
    expect(frame.style.borderRadius).not.toBe("50%");
    expect(parseInt(frame.style.width, 10)).toBeGreaterThan(56);
    Object.defineProperty(img, "naturalWidth", { value: 80, configurable: true });
    Object.defineProperty(img, "naturalHeight", { value: 200, configurable: true });
    fireEvent.load(img);
    expect(frame.dataset.logoShape).toBe("round");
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
