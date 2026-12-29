import { NextRequest } from "next/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

import {
  OPENGRAPH_IMAGE_CACHE_CONTROL,
  OPENGRAPH_IMAGE_CONTENT_TYPE,
} from "../../../../lib/seo/opengraph-image-render";
import * as resolveModule from "../../../../lib/seo/resolve-opengraph-image";

import { GET } from "./route";

vi.mock("../../../../lib/seo/resolve-opengraph-image", () => ({
  resolveOpenGraphImageFields: vi.fn(),
}));

function requestFor(path: string): NextRequest {
  return new NextRequest(new URL(path, "https://vergeo5.example"));
}

async function pngFrom(path: string): Promise<Response> {
  return GET(requestFor(path), {
    params: Promise.resolve({ locale: "en" }),
  });
}

describe("opengraph-image GET route", () => {
  beforeEach(() => {
    vi.mocked(resolveModule.resolveOpenGraphImageFields).mockReset();
  });

  it("returns PNG for home and ignores forged name/price params", async () => {
    vi.mocked(resolveModule.resolveOpenGraphImageFields).mockResolvedValue({
      name: "Itel A70",
      price: "K500.00",
    });

    const forged = await pngFrom(
      "/en/opengraph-image?type=product&slug=itel-a70&name=Forged&price=K999",
    );
    expect(forged.status).toBe(200);
    expect(forged.headers.get("content-type")).toContain(OPENGRAPH_IMAGE_CONTENT_TYPE);
    expect(forged.headers.get("cache-control")).toBe(OPENGRAPH_IMAGE_CACHE_CONTROL);

    const home = await pngFrom("/en/opengraph-image?type=home");
    expect(home.status).toBe(200);
    expect(home.headers.get("cache-control")).toBe(OPENGRAPH_IMAGE_CACHE_CONTROL);

    expect(resolveModule.resolveOpenGraphImageFields).toHaveBeenCalled();
  });

  it("returns plain card when lookup returns null", async () => {
    vi.mocked(resolveModule.resolveOpenGraphImageFields).mockResolvedValue(null);
    const response = await pngFrom("/en/opengraph-image?type=product&slug=unknown-item");
    expect(response.status).toBe(200);
    expect(response.headers.get("content-type")).toContain(OPENGRAPH_IMAGE_CONTENT_TYPE);
    expect(response.headers.get("cache-control")).toBe(OPENGRAPH_IMAGE_CACHE_CONTROL);
    const bytes = await response.arrayBuffer();
    expect(bytes.byteLength).toBeGreaterThan(100);
  });
});
