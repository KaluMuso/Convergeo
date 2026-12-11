import { createServerClient } from "@vergeo/auth/server-client";
import { cookies } from "next/headers";

/** Read ``pwa_install_prompt`` fresh; missing row or error ⇒ OFF (fail closed). */
export async function pwaInstallPromptEnabled(): Promise<boolean> {
  try {
    const cookieStore = await cookies();
    const supabase = createServerClient(cookieStore);
    const { data } = await supabase
      .from("feature_flags")
      .select("enabled")
      .eq("flag", "pwa_install_prompt")
      .maybeSingle();
    return Boolean(data?.enabled);
  } catch {
    return false;
  }
}
