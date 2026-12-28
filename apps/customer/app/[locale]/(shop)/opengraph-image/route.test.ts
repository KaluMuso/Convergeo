import { NextRequest } from "next/server";
import { describe, expect, it } from "vitest";

import { OPENGRAPH_IMAGE_CONTENT_TYPE } from "../../../../lib/seo/opengraph-image-render";

import { GET } from "./route";

function requestFor(path: string): NextRequest {
  return new NextRequest(new URL(path, "https://vergeo5.example"));
}

describe("opengraph-image GET route", () => {
  it("returns PNG for bare, named, and long-name requests", async () => {
    const cases = [
      "/en/opengraph-image",
      "/en/opengraph-image?name=Itel+A70&price=K500.00",
      `/en/opengraph-image?name=${"Shop ".repeat(40)}`,
    ];

    for (const path of cases) {
      const response = await GET(requestFor(path), {
        params: Promise.resolve({ locale: "en" }),
      });
      expect(response.status).toBe(200);
      expect(response.headers.get("content-type")).toContain(OPENGRAPH_IMAGE_CONTENT_TYPE);
      const bytes = await response.arrayBuffer();
      expect(bytes.byteLength).toBeGreaterThan(100);
    }
  });
});
