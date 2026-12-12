// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import clipsMessages from "../../../../../../packages/i18n/messages/en/clips.json";

import { SESSION_USAGE_KEY, addSessionUsage, readSessionUsage } from "./session-usage";
import { SessionUsageNote } from "./session-usage-note";

const MB = 1_048_576;

beforeEach(() => window.sessionStorage.clear());
afterEach(cleanup);

describe("session data counter", () => {
  it("starts at zero", () => {
    expect(readSessionUsage(window.sessionStorage)).toBe(0);
  });

  it("adds each clip once", () => {
    const s = window.sessionStorage;
    expect(addSessionUsage(s, "c1", 2 * MB)).toBe(2 * MB);
    expect(addSessionUsage(s, "c2", 1 * MB)).toBe(3 * MB);
    expect(addSessionUsage(s, "c1", 2 * MB)).toBe(3 * MB);
    expect(readSessionUsage(s)).toBe(3 * MB);
  });

  it("ignores clips with no known size", () => {
    const s = window.sessionStorage;
    expect(addSessionUsage(s, "c1", null)).toBe(0);
    expect(addSessionUsage(s, "c2", 0)).toBe(0);
  });

  it("survives broken stored data and missing storage", () => {
    window.sessionStorage.setItem(SESSION_USAGE_KEY, "not json");
    expect(readSessionUsage(window.sessionStorage)).toBe(0);
    expect(addSessionUsage(null, "c1", MB)).toBe(MB);
    expect(readSessionUsage(undefined)).toBe(0);
  });

  it("shows the rough total in plain words", () => {
    render(
      <NextIntlClientProvider locale="en" messages={{ clips: clipsMessages }} onError={() => {}}>
        <SessionUsageNote bytes={Math.round(12.4 * MB)} />
      </NextIntlClientProvider>,
    );

    expect(screen.getByTestId("clips-session-usage")).toHaveTextContent(
      "About 12 MB used in this session",
    );
  });

  it("shows nothing before any clip has played", () => {
    render(
      <NextIntlClientProvider locale="en" messages={{ clips: clipsMessages }} onError={() => {}}>
        <SessionUsageNote bytes={0} />
      </NextIntlClientProvider>,
    );

    expect(screen.queryByTestId("clips-session-usage")).toBeNull();
  });
});
