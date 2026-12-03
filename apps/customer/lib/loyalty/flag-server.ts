import { createServerClient } from "@vergeo/auth/server-client";
import { cookies } from "next/headers";

/** Read ``loyalty_points`` fresh; fail closed (matches /me/points and rewards page). */
export async function loyaltyPointsEnabled(): Promise<boolean> {
  try {
    const cookieStore = await cookies();
    const supabase = createServerClient(cookieStore);
    const { data } = await supabase
      .from("feature_flags")
      .select("enabled")
      .eq("flag", "loyalty_points")
      .maybeSingle();
    return Boolean(data?.enabled);
  } catch {
    return false;
  }
}
