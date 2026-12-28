import { createOpenGraphImageResponse } from "../../../../lib/seo/opengraph-image-render";

import type { NextRequest } from "next/server";

/**
 * Dynamic share card (name + optional price). Implemented as a Route Handler so
 * query params work; Next.js does not pass searchParams to `opengraph-image.tsx`.
 * Keep imports tiny — no `@vergeo/i18n` or `@vergeo/ui` (Vercel 1 MB edge limit).
 */
export const runtime = "edge";

type RouteContext = {
  params: Promise<{ locale: string }>;
};

export async function GET(request: NextRequest, context: RouteContext): Promise<Response> {
  const { locale } = await context.params;
  const { searchParams } = new URL(request.url);
  const name = searchParams.get("name");
  const price = searchParams.get("price");

  return createOpenGraphImageResponse(locale, { name, price });
}
