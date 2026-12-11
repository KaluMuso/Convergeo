import { createServerClient } from "@vergeo/auth/server-client";
import { cookies } from "next/headers";

async function readFlag(flag: string): Promise<boolean> {
  try {
    const cookieStore = await cookies();
    const supabase = createServerClient(cookieStore);
    const { data } = await supabase
      .from("feature_flags")
      .select("enabled")
      .eq("flag", flag)
      .maybeSingle();
    return Boolean(data?.enabled);
  } catch {
    return false;
  }
}

/** Customer clips need both master ``clips`` and ``clips_customer``; fail closed. */
export async function customerClipsEnabled(): Promise<boolean> {
  const [clips, customer] = await Promise.all([readFlag("clips"), readFlag("clips_customer")]);
  return clips && customer;
}
