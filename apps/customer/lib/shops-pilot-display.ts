import { createServerClient } from "@vergeo/auth/server-client";
import { cookies } from "next/headers";

import { absoluteApiUrl } from "./api-base-url";
import { fetchRead } from "./fetch-read";

export type ShopsPilotDisplay = {
  showPilotBanner: boolean;
  codCapNgwee: number | null;
  payoutThresholdNgwee: number | null;
};

function nonNegativeInt(value: unknown): number | null {
  return typeof value === "number" && Number.isSafeInteger(value) && value >= 0 ? value : null;
}

/** Missing `feature_flags` row or read error => OFF (same as vendor feature flags). */
export async function readPublicFeatureFlag(flag: string): Promise<boolean> {
  try {
    const cookieStore = await cookies();
    const supabase = createServerClient(cookieStore);
    const { data } = await supabase
      .from("feature_flags")
      .select("enabled")
      .eq("flag", flag)
      .maybeSingle();
    return data?.enabled === true;
  } catch {
    return false;
  }
}

type PublicPilotAmountsPayload = {
  cod_cap_ngwee?: unknown;
  payout_threshold_ngwee?: unknown;
};

/** Best-effort read from existing public config surfaces (no hard-coded K amounts). */
async function fetchPublicPilotAmounts(): Promise<{
  codCapNgwee: number | null;
  payoutThresholdNgwee: number | null;
}> {
  const url = absoluteApiUrl("/public/config/storefront");
  if (!url) {
    return { codCapNgwee: null, payoutThresholdNgwee: null };
  }
  try {
    const response = await fetchRead(url, { next: { revalidate: 60 } });
    if (!response.ok) {
      return { codCapNgwee: null, payoutThresholdNgwee: null };
    }
    const payload = (await response.json()) as PublicPilotAmountsPayload;
    return {
      codCapNgwee: nonNegativeInt(payload.cod_cap_ngwee),
      payoutThresholdNgwee: nonNegativeInt(payload.payout_threshold_ngwee),
    };
  } catch {
    return { codCapNgwee: null, payoutThresholdNgwee: null };
  }
}

/** Pilot shops strip: flag `shops_pilot_banner` (missing row => OFF). */
export async function fetchShopsPilotDisplay(): Promise<ShopsPilotDisplay> {
  const [showPilotBanner, amounts] = await Promise.all([
    readPublicFeatureFlag("shops_pilot_banner"),
    fetchPublicPilotAmounts(),
  ]);
  return {
    showPilotBanner,
    ...amounts,
  };
}
