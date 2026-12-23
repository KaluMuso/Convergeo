import { afterEach, describe, expect, it, vi } from "vitest";

import { cldLqipUrl, cldSrcSet, cldUrl, sanitizePublicId } from "./cloudinary-url";

const CLOUD = "vergeo5-dev";
afterEach(() => vi.unstubAllEnvs());

describe("cloudinary-url", () => {
  it("uses local variants only for the exact admitted CI image", () => {
    vi.stubEnv("NEXT_PUBLIC_CI_PERF_HARNESS", "1");
    vi.stubEnv("NEXT_PUBLIC_DEPLOYMENT_PLANE", "preview");
    vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", "http://10.1.2.3:8000");
    vi.stubEnv("NEXT_PUBLIC_SITE_URL", "http://localhost:3000");
    expect(cldUrl("ci-perf/smartphone-x1", { width: 720 })).toBe("/api/ci-perf-media?width=720");
    expect(cldUrl("ci-perf/smartphone-x1", { width: 1440 })).toBe("/api/ci-perf-media?width=1200");
    expect(cldUrl("ci-perf/smartphone-x1", { width: 2160 })).toBe("/api/ci-perf-media?width=1200");
    expect(() => cldUrl("ci-perf/smartphone-x1", { width: 999 })).toThrow(/Unsupported/);
    expect(() => cldUrl("ci-perf/smartphone-x1", { width: 2161 })).toThrow(/Unsupported/);
    expect(cldLqipUrl("ci-perf/smartphone-x1")).toBe("/api/ci-perf-media?width=24");
    expect(cldSrcSet("ci-perf/smartphone-x1")).toBe(
      "/api/ci-perf-media?width=360 360w, /api/ci-perf-media?width=720 720w, /api/ci-perf-media?width=1080 1080w",
    );
    expect(cldUrl("vergeo5/demo/phone-a", { width: 720, cloudName: CLOUD })).toMatch(
      /^https:\/\/res.cloudinary.com\//,
    );
    expect(cldUrl("ci-perf/other", { width: 720, cloudName: CLOUD })).toMatch(
      /^https:\/\/res.cloudinary.com\//,
    );
    expect(cldUrl("ci-perf/other", { width: 2160, cloudName: CLOUD })).toContain("w_2160/");
  });
  it("never adds a local media path to ordinary production or missing-plane builds", () => {
    vi.stubEnv("NEXT_PUBLIC_CI_PERF_HARNESS", "");
    vi.stubEnv("NEXT_PUBLIC_DEPLOYMENT_PLANE", "preview");
    expect(cldUrl("ci-perf/smartphone-x1", { width: 720, cloudName: CLOUD })).toMatch(
      /^https:\/\/res.cloudinary.com\//,
    );
    expect(cldUrl("ci-perf/smartphone-x1", { width: 2160, cloudName: CLOUD })).toContain("w_2160/");
    vi.stubEnv("NEXT_PUBLIC_CI_PERF_HARNESS", "1");
    vi.stubEnv("NEXT_PUBLIC_DEPLOYMENT_PLANE", "production");
    expect(cldUrl("ci-perf/smartphone-x1", { width: 720, cloudName: CLOUD })).toMatch(
      /^https:\/\/res.cloudinary.com\//,
    );
    vi.stubEnv("NEXT_PUBLIC_DEPLOYMENT_PLANE", "");
    expect(cldUrl("ci-perf/smartphone-x1", { width: 720, cloudName: CLOUD })).toMatch(
      /^https:\/\/res.cloudinary.com\//,
    );
  });
  it("builds exact URL shape with f_auto and q_auto", () => {
    const url = cldUrl("products/phone.jpg", { width: 720, cloudName: CLOUD });
    expect(url).toBe(
      "https://res.cloudinary.com/vergeo5-dev/image/upload/f_auto,q_auto,w_720/products/phone.jpg",
    );
  });

  it("preserves slashes in publicId without encoding", () => {
    const url = cldUrl("folder/nested/image.jpg", {
      width: 360,
      cloudName: CLOUD,
    });
    expect(url).toContain("/folder/nested/image.jpg");
    expect(url).not.toContain("%2F");
  });

  it("builds 360/720/1080 srcset string", () => {
    const srcset = cldSrcSet("hero.jpg", { cloudName: CLOUD });
    expect(srcset).toContain(" 360w");
    expect(srcset).toContain(" 720w");
    expect(srcset).toContain(" 1080w");
    expect(srcset).toContain("f_auto,q_auto");
    expect(srcset.match(/\d+w/g)?.length).toBe(3);
  });

  it("builds LQIP variant with blur params", () => {
    const url = cldLqipUrl("thumb.jpg", { cloudName: CLOUD });
    expect(url).toBe(
      "https://res.cloudinary.com/vergeo5-dev/image/upload/w_24,e_blur:1000,q_30/thumb.jpg",
    );
  });

  it("throws on empty publicId", () => {
    expect(() => cldUrl("", { width: 360, cloudName: CLOUD })).toThrow(/empty/i);
    expect(() => cldUrl("   ", { width: 360, cloudName: CLOUD })).toThrow(/empty/i);
  });

  it("neutralizes protocol-smuggling publicId", () => {
    const smuggled = "https://evil.example/steal.jpg";
    const sanitized = sanitizePublicId(smuggled);
    expect(sanitized).not.toContain("://");
    expect(sanitized).toBe("evil.example/steal.jpg");

    const url = cldUrl(smuggled, { width: 360, cloudName: CLOUD });
    expect(url.startsWith("https://res.cloudinary.com/")).toBe(true);
    expect(url).toContain("/evil.example/steal.jpg");
    expect(url).not.toContain("https://evil.example");
  });

  it("only constructs res.cloudinary.com URLs", () => {
    const url = cldUrl("safe.jpg", { width: 360, cloudName: CLOUD });
    expect(url).toMatch(/^https:\/\/res\.cloudinary\.com\//);
  });

  it("soft-fails to empty string when cloud name is missing", () => {
    const previous = process.env.NEXT_PUBLIC_CLOUDINARY_CLOUD_NAME;
    delete process.env.NEXT_PUBLIC_CLOUDINARY_CLOUD_NAME;
    expect(cldUrl("safe.jpg", { width: 360 })).toBe("");
    expect(cldLqipUrl("safe.jpg")).toBe("");
    if (previous === undefined) {
      delete process.env.NEXT_PUBLIC_CLOUDINARY_CLOUD_NAME;
    } else {
      process.env.NEXT_PUBLIC_CLOUDINARY_CLOUD_NAME = previous;
    }
  });
});

describe("cldLogoUrl / cldCoverUrl", () => {
  it("never crops logos: c_pad,b_auto at the frame aspect, c_limit for aspect probes", async () => {
    const { cldLogoUrl } = await import("./cloudinary-url");
    const stored = "https://res.cloudinary.com/demo/image/upload/v1/shops/logo.png";
    expect(cldLogoUrl(stored, { width: 240 })).toBe(
      "https://res.cloudinary.com/demo/image/upload/f_auto,q_auto,c_limit,w_240/v1/shops/logo.png",
    );
    expect(cldLogoUrl(stored, { width: 240, pad: true })).toContain("c_pad,b_auto,ar_1:1");
    expect(cldLogoUrl(stored, { width: 240, pad: true, ar: "7:4" })).toContain(
      "c_pad,b_auto,ar_7:4",
    );
    expect(cldLogoUrl("shops/logo", { width: 160, cloudName: "demo" })).toBe(
      "https://res.cloudinary.com/demo/image/upload/f_auto,q_auto,c_limit,w_160/shops/logo",
    );
    expect(cldLogoUrl("http://insecure.example/logo.png", { width: 160 })).toBe("");
    expect(cldLogoUrl("https://other.example/logo.png", { width: 160 })).toBe("");
  });

  it("smart-crops covers with c_fill,g_auto at 21:9", async () => {
    const { cldCoverUrl } = await import("./cloudinary-url");
    expect(cldCoverUrl("shops/cover", { width: 720, cloudName: "demo" })).toBe(
      "https://res.cloudinary.com/demo/image/upload/f_auto,q_auto,c_fill,g_auto,w_720,h_309/shops/cover",
    );
  });

  it("resizes a stored Cloudinary upload link and refuses other hosts", async () => {
    const { cldCoverUrl } = await import("./cloudinary-url");
    expect(
      cldCoverUrl("https://res.cloudinary.com/demo/image/upload/v1/shops/cover.jpg", {
        width: 360,
      }),
    ).toBe(
      "https://res.cloudinary.com/demo/image/upload/f_auto,q_auto,c_fill,g_auto,w_360,h_154/v1/shops/cover.jpg",
    );
    expect(cldCoverUrl("https://example.com/cover.jpg", { width: 360 })).toBe("");
    expect(cldCoverUrl("http://res.cloudinary.com/demo/image/upload/a.jpg", { width: 360 })).toBe(
      "",
    );
  });
});
