import { parseOgImageQuery } from "../../../../lib/seo/opengraph-image-query";
import { createOpenGraphImageResponse } from "../../../../lib/seo/opengraph-image-render";
import { resolveOpenGraphImageFields } from "../../../../lib/seo/resolve-opengraph-image";

import type { NextRequest } from "next/server";

/**
 * Dynamic share card. Implemented as a Route Handler so query params work;
 * Next.js does not pass searchParams to `opengraph-image.tsx`.
 * Only `type` + `slug` are read; name/price come from public catalog reads.
 * Keep imports tiny — no `@vergeo/i18n` request wiring or `@vergeo/ui` (edge limit).
 */
export const runtime = "edge";

type RouteContext = {
  params: Promise<{ locale: string }>;
};

export async function GET(request: NextRequest, context: RouteContext): Promise<Response> {
  const { locale } = await context.params;
  const { searchParams } = new URL(request.url);
  const parsed = parseOgImageQuery(searchParams);
  const resolved = await resolveOpenGraphImageFields(parsed);

  return createOpenGraphImageResponse(locale, {
    name: resolved?.name ?? null,
    price: resolved?.price ?? null,
  });
}
