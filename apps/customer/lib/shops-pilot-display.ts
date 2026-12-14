import { createServerClient } from "@vergeo/auth/server-client";
import { cookies } from "next/headers";

/**
 * Display defaults mirror `platform_config` seeds and API fallbacks
 * (`cod_cap_ngwee`, `payout_threshold_ngwee`). Used when no authenticated
 * config surface is available to the customer app.
 */
export const SHOPS_PILOT_DISPLAY_DEFAULTS = {
  codCapNgwee: 50_000,
  payoutThresholdNgwee: 30_000,
} as const;

export type ShopsPilotDisplay = {
  showPilotBanner: boolean;
  codCapNgwee: number;
  payoutThresholdNgwee: number;
};

async function readFeatureFlag(flag: string): Promise<boolean | null> {
  try {
    const cookieStore = await cookies();
    const supabase = createServerClient(cookieStore);
    const { data } = await supabase
      .from("feature_flags")
      .select("enabled")
      .eq("flag", flag)
      .maybeSingle();
    if (data === null || data === undefined) {
      return null;
    }
    return Boolean(data.enabled);
  } catch {
    return null;
  }
}

/** Pilot shops strip: flag `shops_pilot_banner` (missing row => show). */
export async function fetchShopsPilotDisplay(): Promise<ShopsPilotDisplay> {
  const flag = await readFeatureFlag("shops_pilot_banner");
  return {
    showPilotBanner: flag === null ? true : flag,
    codCapNgwee: SHOPS_PILOT_DISPLAY_DEFAULTS.codCapNgwee,
    payoutThresholdNgwee: SHOPS_PILOT_DISPLAY_DEFAULTS.payoutThresholdNgwee,
  };
}
