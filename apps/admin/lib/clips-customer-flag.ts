import { createServerClient } from "@vergeo/auth/server-client";
import { cookies } from "next/headers";

/**
 * Whether shopper-uploaded clips are enabled (`clips_customer`, default OFF).
 * Fail closed — an unreadable flag is not permission to show the surface.
 */
export async function clipsCustomerEnabled(): Promise<boolean> {
  try {
    const cookieStore = await cookies();
    const supabase = createServerClient(cookieStore);
    const { data } = await supabase
      .from("feature_flags")
      .select("enabled")
      .eq("flag", "clips_customer")
      .maybeSingle();
    return Boolean(data?.enabled);
  } catch {
    return false;
  }
}
