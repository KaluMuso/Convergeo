import { createServerClient } from "@vergeo/auth/server-client";
import { cookies } from "next/headers";

/** Feature flag `on_demand_revalidate` — missing row = OFF (fail closed). */
export async function onDemandRevalidateEnabled(): Promise<boolean> {
  try {
    const cookieStore = await cookies();
    const supabase = createServerClient(cookieStore);
    const { data } = await supabase
      .from("feature_flags")
      .select("enabled")
      .eq("flag", "on_demand_revalidate")
      .maybeSingle();
    return Boolean(data?.enabled);
  } catch {
    return false;
  }
}

/** Route handler / tests: env + flag (env cannot override missing secret). */
export function revalidateSecretConfigured(): boolean {
  const secret = process.env.REVALIDATE_SECRET?.trim();
  return Boolean(secret && secret.length >= 16);
}
