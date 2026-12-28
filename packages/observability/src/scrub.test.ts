import { readFileSync } from "node:fs";

import { afterEach, describe, expect, it, vi } from "vitest";

import {
  EMAIL_MASK,
  PHONE_MASK,
  REDACTED,
  TOKEN_MASK,
  browserSentryEnv,
  isSentryTestEndpointEnabled,
  resolveEnvironment,
  resolveReleaseSha,
  scrub,
  scrubOrDrop,
} from "./scrub";

const PHONE = "+260977123456";
const LOCAL_PHONE = "0977123456";
const EMAIL = "buyer@example.com";
const BEARER = "Bearer sk_live_supersecrettoken0099";
const JWT = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.abc-123_XYZ";

const fixtures = JSON.parse(
  readFileSync(new URL("./phone-fixtures.json", import.meta.url), "utf8"),
) as { positives: string[]; negatives: string[] };

const textFixtures = JSON.parse(
  readFileSync(new URL("./text-fixtures.json", import.meta.url), "utf8"),
) as { masked: { text: string; expect: string }[]; untouched: string[] };

describe("scrub", () => {
  it.each(textFixtures.masked)("masks shared text fixture: $expect", ({ text, expect: want }) => {
    expect(scrub(text)).toBe(want);
  });

  it.each(textFixtures.untouched)("leaves ordinary text alone: %s", (text) => {
    expect(scrub(text)).toBe(text);
  });

  it("redacts personal and raw-value keys", () => {
    const scrubbed = scrub({
      fullName: "Jane Example",
      nrc_number: "x",
      date_of_birth: "2000-01-01",
      vars: { anything: "Jane" },
      query_string: "q=Jane",
      filename: "app/page.js",
    }) as Record<string, unknown>;
    const { filename, ...rest } = scrubbed;
    expect(filename).toBe("app/page.js");
    expect(new Set(Object.values(rest))).toEqual(new Set([REDACTED]));
  });

  it("redacts sensitive keys including cookies, payments, and signatures", () => {
    const scrubbed = scrub({
      cookie: "session=abc",
      refresh_token: "rt_1",
      access_token: BEARER,
      service_role_key: "srk",
      "x-lenco-signature": "deadbeef",
      webhook_signature: "sig",
      payment_payload: { amount: 100 },
      card_number: "4622943127013705",
      cvv: "838",
      quantity: 3,
      order_id: "ord-safe-1",
    }) as Record<string, unknown>;

    expect(scrubbed.cookie).toBe(REDACTED);
    expect(scrubbed.refresh_token).toBe(REDACTED);
    expect(scrubbed.access_token).toBe(REDACTED);
    expect(scrubbed.service_role_key).toBe(REDACTED);
    expect(scrubbed["x-lenco-signature"]).toBe(REDACTED);
    expect(scrubbed.webhook_signature).toBe(REDACTED);
    expect(scrubbed.payment_payload).toBe(REDACTED);
    expect(scrubbed.card_number).toBe(REDACTED);
    expect(scrubbed.cvv).toBe(REDACTED);
    expect(scrubbed.quantity).toBe(3);
    expect(scrubbed.order_id).toBe("ord-safe-1");
  });

  it("masks free-text phone, email, and tokens", () => {
    const msg = scrub(
      `login failed for ${EMAIL} from ${PHONE} using ${BEARER} and jwt ${JWT} local ${LOCAL_PHONE}`,
    ) as string;
    expect(msg).toContain(EMAIL_MASK);
    expect(msg).toContain(PHONE_MASK);
    expect(msg).toContain(TOKEN_MASK);
    expect(msg).not.toContain(EMAIL);
    expect(msg).not.toContain(PHONE);
    expect(msg).not.toContain(LOCAL_PHONE);
    expect(msg).not.toContain("supersecrettoken");
  });

  it.each(fixtures.positives)("masks formatted phone %j", (n: string) => {
    expect(scrub(`call ${n} now`)).toBe(`call ${PHONE_MASK} now`);
  });

  it.each(fixtures.negatives)("leaves non-phone text alone %j", (t: string) => {
    expect(scrub(t)).toBe(t);
  });

  it("masks formatted numbers in every event part", () => {
    const number = "+260 977 123 456";
    const local = "0977-123-456";
    const event = {
      message: `a ${number}`,
      logentry: { message: `b ${local}`, params: [`c ${number}`] },
      exception: { values: [{ type: "ValueError", value: `bad ${number}` }] },
      extra: { note: `call ${local}` },
      contexts: { job: { detail: `to ${number}` } },
      tags: { hint: local },
      request: {
        url: `https://api.example.invalid/x?to=%2B260%20977%20123%20456&n=${local}`,
        query_string: "to=+260+977+123+456",
        data: { free_text: `ring ${local}` },
      },
      breadcrumbs: { values: [{ message: `sent to ${number}`, data: { body: `hi ${local}` } }] },
    };
    const dumped = JSON.stringify(scrub(event));
    for (const needle of ["977", "123 456", "123-456", "123+456", "123%20456"]) {
      expect(dumped).not.toContain(needle);
    }
    expect(dumped).toContain(PHONE_MASK);
  });

  it("scrubOrDrop returns the scrubbed value", () => {
    expect(scrubOrDrop({ message: "0977 123 456" })).toEqual({ message: PHONE_MASK });
  });

  it("scrubOrDrop fails closed (null) when scrubbing throws", () => {
    let deep: Record<string, unknown> = { message: "0977123456" };
    for (let i = 0; i < 200_000; i += 1) deep = { extra: deep };
    expect(scrubOrDrop(deep)).toBeNull();
  });

  it("scrubs long inputs quickly", () => {
    const start = performance.now();
    for (const text of ["0 ".repeat(100_000), "+260" + "1 ".repeat(50_000), "(".repeat(100_000)]) {
      expect(typeof scrub(text)).toBe("string");
    }
    expect(performance.now() - start).toBeLessThan(5000);
  });
});

describe("browserSentryEnv", () => {
  afterEach(() => vi.unstubAllEnvs());

  it("maps the NEXT_PUBLIC_* sources onto the names the resolvers read", () => {
    vi.stubEnv("NEXT_PUBLIC_VERCEL_GIT_COMMIT_SHA", "abc123");
    vi.stubEnv("NEXT_PUBLIC_VERCEL_ENV", "production");
    for (const k of [
      "NEXT_PUBLIC_SENTRY_RELEASE",
      "NEXT_PUBLIC_SENTRY_ENVIRONMENT",
      "NEXT_PUBLIC_VERGEO_BUILD_ID",
      "NEXT_PUBLIC_VERGEO_ENV",
    ]) {
      vi.stubEnv(k, "");
    }
    expect(resolveReleaseSha(browserSentryEnv())).toBe("abc123");
    expect(resolveEnvironment(browserSentryEnv())).toBe("production");
  });

  it("prefers the explicit Sentry settings", () => {
    vi.stubEnv("NEXT_PUBLIC_SENTRY_RELEASE", "rel1");
    vi.stubEnv("NEXT_PUBLIC_SENTRY_ENVIRONMENT", "staging");
    expect(resolveReleaseSha(browserSentryEnv())).toBe("rel1");
    expect(resolveEnvironment(browserSentryEnv())).toBe("staging");
  });
});
