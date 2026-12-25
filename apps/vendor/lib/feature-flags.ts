/** Zamtel seller payouts — missing `feature_flags` row is OFF (hidden by default). */
export const PAYOUT_ZAMTEL_ENABLED_FLAG = "payout_zamtel_enabled";

/** Parse `platform_config.value` when it stores a JSON string array. */
export function parseStringAllowlist(raw: unknown): string[] {
  let value = raw;
  if (typeof value === "string") {
    try {
      value = JSON.parse(value);
    } catch {
      return [];
    }
  }
  if (!Array.isArray(value)) {
    return [];
  }
  return value.filter((item): item is string => typeof item === "string" && item.trim().length > 0);
}

async function readFeatureFlag(
  supabase: ReturnType<typeof import("@vergeo/auth/server-client").createServerClient>,
  flag: string,
): Promise<boolean> {
  try {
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

export { readFeatureFlag };

/** Private supplier invoice photo upload — missing `feature_flags` row is OFF. */
export const SUPPLIER_INVOICE_UPLOAD_FLAG = "supplier_invoice_upload";
