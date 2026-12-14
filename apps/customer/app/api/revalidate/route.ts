import { timingSafeEqual } from "node:crypto";

import { revalidatePath, revalidateTag } from "next/cache";

import type { NextRequest } from "next/server";

export const runtime = "nodejs";

type RevalidateBody = {
  tags?: string[];
  paths?: string[];
};

function secretsMatch(provided: string, expected: string): boolean {
  const left = Buffer.from(provided);
  const right = Buffer.from(expected);
  if (left.length !== right.length) {
    return false;
  }
  return timingSafeEqual(left, right);
}

/**
 * On-demand ISR bust for tagged fetches (reviews, products, etc.).
 * Called from the API after mutations; no-op when CUSTOMER_REVALIDATE_SECRET is unset.
 */
export async function POST(request: NextRequest): Promise<Response> {
  const expected = process.env.CUSTOMER_REVALIDATE_SECRET?.trim();
  if (!expected) {
    return Response.json({ error: { code: "unavailable" } }, { status: 503 });
  }

  const provided = request.headers.get("x-revalidate-secret")?.trim();
  if (!provided || !secretsMatch(provided, expected)) {
    return Response.json({ error: { code: "unauthorized" } }, { status: 401 });
  }

  let body: RevalidateBody;
  try {
    body = (await request.json()) as RevalidateBody;
  } catch {
    return Response.json({ error: { code: "bad_request" } }, { status: 400 });
  }

  for (const tag of body.tags ?? []) {
    if (typeof tag === "string" && tag.length > 0) {
      revalidateTag(tag);
    }
  }
  for (const path of body.paths ?? []) {
    if (typeof path === "string" && path.startsWith("/")) {
      revalidatePath(path);
    }
  }

  return Response.json({ ok: true });
}
