// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { readFileSync } from "node:fs";
import { join } from "node:path";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { glassClass } from "./glass";
import { VerticalEventPoster } from "./vertical-event-poster";

afterEach(() => {
  cleanup();
});

const copy = {
  title: "Lusaka Jazz Night",
  imageAlt: "Poster for Lusaka Jazz Night",
  dateLabel: "Saturday, 20 December 2026, 7:00 pm",
  venueLabel: "Mulungushi International Conference Centre",
  dateAriaLabel: "Date",
  venueAriaLabel: "Venue",
};

describe("VerticalEventPoster", () => {
  it("renders a 4:5 poster with date and venue on the glass strip", () => {
    render(<VerticalEventPoster {...copy} imageSrc="https://example.com/poster.webp" priority />);

    const frame = screen.getByTestId("vertical-event-poster-frame");
    expect(frame).toHaveStyle({ aspectRatio: "4 / 5" });

    const image = screen.getByTestId("vertical-event-poster-image");
    expect(image).toHaveAttribute("src", "https://example.com/poster.webp");
    expect(image).toHaveAttribute("alt", copy.imageAlt);
    expect(image).toHaveAttribute("fetchpriority", "high");

    const strip = screen.getByTestId("vertical-event-poster-strip");
    expect(strip).toHaveClass(...glassClass("strip").split(" "));
    expect(strip).toHaveStyle({ left: "0.75rem", right: "0.75rem", bottom: "0.75rem" });
    expect(screen.getByRole("heading", { level: 1, name: copy.title })).toBeInTheDocument();
    expect(screen.getByText(copy.dateLabel)).toBeInTheDocument();
    expect(screen.getByText(copy.venueLabel)).toBeInTheDocument();
  });

  it("uses a panel fallback when no image URL is provided", () => {
    render(<VerticalEventPoster {...copy} imageSrc={null} />);

    expect(screen.queryByTestId("vertical-event-poster-image")).not.toBeInTheDocument();
    const fallback = screen.getByTestId("vertical-event-poster-fallback");
    expect(fallback).toHaveClass("bg-panel");
    expect(fallback).toHaveAttribute("aria-label", copy.imageAlt);
    expect(screen.getByTestId("vertical-event-poster-strip")).toHaveClass("v-glass--strip");
  });

  it("keeps poster chrome on glass and token classes (no ad-hoc hex)", () => {
    const source = readFileSync(join(__dirname, "vertical-event-poster.tsx"), "utf8");
    expect(source).toContain('glassClass("strip")');
    expect(source).toContain('aspectRatio: "4 / 5"');
    expect(source).not.toMatch(/#[0-9a-fA-F]{3,8}/);
    expect(source).not.toMatch(/bg-\[#|text-\[#/);
  });
});
