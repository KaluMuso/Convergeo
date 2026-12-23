import { afterEach, describe, expect, it, vi } from "vitest";

import VerifyVendorPage, { generateMetadata } from "./page";

const { notFound } = vi.hoisted(() => ({
  notFound: vi.fn(() => {
    throw new Error("NEXT_NOT_FOUND");
  }),
}));

vi.mock("next/navigation", () => ({ notFound, useRouter: vi.fn() }));

const props = {
  params: Promise.resolve({ locale: "en" }),
  searchParams: Promise.resolve({ slug: "demo-shop" }),
};

describe("/verify flag", () => {
  afterEach(() => {
    vi.unstubAllEnvs();
  });

  it.each(["", "false", "1"])("answers 404 when the flag is %o", async (value) => {
    vi.stubEnv("NEXT_PUBLIC_VENDOR_VERIFY_ENABLED", value);
    await expect(VerifyVendorPage(props)).rejects.toThrow("NEXT_NOT_FOUND");
    await expect(generateMetadata(props)).resolves.toEqual({});
  });
});
