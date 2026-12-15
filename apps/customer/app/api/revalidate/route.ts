import { revalidatePath, revalidateTag } from "next/cache";

import {
  isAllowedIsrTag,
  vendorSlugFromVendorTag,
  vendorStorefrontPathsForSlug,
} from "../../../lib/cache/isr-tags";
import {
  onDemandRevalidateEnabled,
  revalidateSecretConfigured,
} from "../../../lib/cache/on-demand-revalidate-flag";
import { nonceWasReplayed } from "../../../lib/cache/revalidate-nonce-store";
import {
  parseRevalidateBody,
  revalidateTimestampOk,
  verifyRevalidateSignature,
} from "../../../lib/cache/revalidate-auth";
import { checkRevalidateRateLimit } from "../../../lib/cache/revalidate-rate-limit";

import type { NextRequest } from "next/server";

export const runtime = "nodejs";

function clientIp(request: NextRequest): string {
  const forwarded = request.headers.get("x-forwarded-for");
  if (forwarded) {
    return forwarded.split(",")[0]?.trim() || "unknown";
  }
  return request.headers.get("x-real-ip")?.trim() || "unknown";
}

function unauthorized(): Response {
  return new Response(null, { status: 401 });
}

function badRequest(): Response {
  return new Response(null, { status: 400 });
}

export async function POST(request: NextRequest): Promise<Response> {
  if (!(await onDemandRevalidateEnabled())) {
    return new Response(null, { status: 404 });
  }

  const secret = process.env.REVALIDATE_SECRET?.trim();
  if (!secret || !revalidateSecretConfigured()) {
    return unauthorized();
  }

  if (!checkRevalidateRateLimit(`revalidate:${clientIp(request)}`)) {
    return new Response(null, { status: 429 });
  }

  let body: unknown;
  try {
    body = await request.json();
  } catch {
    return badRequest();
  }

  const payload = parseRevalidateBody(body);
  if (!payload) {
    return badRequest();
  }

  if (!revalidateTimestampOk(payload.ts)) {
    return badRequest();
  }

  const signature = request.headers.get("x-revalidate-signature")?.trim();
  if (!signature || !verifyRevalidateSignature(payload, signature, secret)) {
    return unauthorized();
  }

  if (nonceWasReplayed(payload.nonce)) {
    return badRequest();
  }

  const uniqueTags = [...new Set(payload.tags)];
  if (uniqueTags.some((tag) => !isAllowedIsrTag(tag))) {
    return badRequest();
  }

  for (const tag of uniqueTags) {
    revalidateTag(tag);
  }

  const storefrontSlugs = new Set<string>();
  for (const tag of uniqueTags) {
    const slug = vendorSlugFromVendorTag(tag);
    if (slug) {
      storefrontSlugs.add(slug);
    }
  }
  for (const vendorSlug of storefrontSlugs) {
    for (const path of vendorStorefrontPathsForSlug(vendorSlug)) {
      revalidatePath(path);
    }
  }

  return new Response(null, { status: 204 });
}
