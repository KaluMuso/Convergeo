// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { CloudinaryImageStatic } from "./cloudinary-image-static";

afterEach(() => {
  cleanup();
});

describe("CloudinaryImageStatic", () => {
  it("renders img with srcset, sizes, loading=lazy, and decoding=async", () => {
    render(
      <CloudinaryImageStatic
        publicId="catalog/phone.jpg"
        alt="Smartphone on display"
        cloudName="test-cloud"
      />,
    );

    const img = screen.getByRole("img", { name: "Smartphone on display" });
    expect(img).toHaveAttribute("srcset");
    expect(img.getAttribute("srcset")).toContain("360w");
    expect(img).toHaveAttribute("sizes");
    expect(img).toHaveAttribute("loading", "lazy");
    expect(img).toHaveAttribute("decoding", "async");
  });

  it.each([
    [48, [96, 96, 160]],
    [56, [96, 160, 240]],
    [60, [96, 160, 240]],
    [80, [96, 160, 240]],
    [86, [96, 240, 360]],
    [100, [160, 240, 360]],
  ] as const)("offers sharp 1x, 2x and 3x candidates for a %ipx thumbnail", (size, expected) => {
    render(
      <CloudinaryImageStatic
        publicId="phone"
        alt="Phone"
        cloudName="demo"
        thumbnail
        sizes={`${size}px`}
      />,
    );
    const image = screen.getByRole<HTMLImageElement>("img");
    const widths = image.srcset.split(", ").map((entry) => {
      const [url, descriptor] = entry.split(" ");
      const width = Number.parseInt(descriptor ?? "", 10);
      expect(url).toContain(`w_${width}/`);
      return width;
    });
    const slot = Number.parseInt(image.sizes, 10);
    expect([1, 2, 3].map((dpr) => widths.find((width) => width >= slot * dpr))).toEqual(expected);
  });

  it("disables lazy loading when priority is set", () => {
    render(
      <CloudinaryImageStatic
        publicId="hero.jpg"
        alt="Hero banner"
        priority
        cloudName="test-cloud"
      />,
    );

    const img = screen.getByRole("img", { name: "Hero banner" });
    expect(img).toHaveAttribute("loading", "eager");
  });

  it("applies aspect-ratio on the container", () => {
    render(
      <CloudinaryImageStatic
        publicId="square.jpg"
        alt="Square product"
        ratio="4/3"
        cloudName="test-cloud"
      />,
    );

    const box = screen.getByTestId("cloudinary-image-box");
    expect(box).toHaveStyle({ aspectRatio: "4/3" });
  });

  it("reserves intrinsic dimensions from width + ratio to reduce CLS", () => {
    render(
      <CloudinaryImageStatic
        publicId="product.jpg"
        alt="Product"
        width={360}
        ratio="4/3"
        cloudName="test-cloud"
      />,
    );

    const img = screen.getByRole("img", { name: "Product" });
    expect(img).toHaveAttribute("width", "360");
    expect(img).toHaveAttribute("height", "270");
  });

  it("shows a labelled fallback when cloud name is missing", () => {
    render(
      <CloudinaryImageStatic
        publicId="catalog/phone.jpg"
        alt="Smartphone on display"
        fallbackLabel="No images yet"
      />,
    );

    // Labelled for assistive tech, but never paints raw text into the stage.
    const stage = screen.getByTestId("cloudinary-image-fallback");
    expect(stage).toHaveAccessibleName("No images yet");
    expect(stage).toHaveTextContent("");
    expect(screen.queryByRole("img", { name: "Smartphone on display" })).not.toBeInTheDocument();
  });
});
