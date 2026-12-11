import { createServerClient } from "@vergeo/auth/server-client";
import { cookies } from "next/headers";

import { absoluteApiUrl } from "../api-base-url";

import type { BusinessGate } from "./business-gate-policy";

export type { BusinessGate } from "./business-gate-policy";
export { suppliesRouteAllowed } from "./business-gate-policy";

export async function resolveBusinessGate(): Promise<BusinessGate> {
  const cookieStore = await cookies();
  const supabase = createServerClient(cookieStore);
  const {
    data: { session },
  } = await supabase.auth.getSession();
  const accessToken = session?.access_token ?? null;
  if (!accessToken) {
    return { accessToken: null, eligible: false };
  }

  const url = absoluteApiUrl("/business/status");
  if (!url) {
    return { accessToken, eligible: false };
  }

  try {
    const response = await fetch(url, {
      headers: { Authorization: `Bearer ${accessToken}` },
      cache: "no-store",
    });
    if (!response.ok) {
      return { accessToken, eligible: false };
    }
    const payload = (await response.json()) as { eligible?: boolean };
    return { accessToken, eligible: payload.eligible === true };
  } catch {
    return { accessToken, eligible: false };
  }
}
