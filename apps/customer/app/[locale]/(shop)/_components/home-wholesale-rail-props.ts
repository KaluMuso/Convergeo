import { createServerClient } from "@vergeo/auth/server-client";
import { cookies } from "next/headers";

import { createBusinessApiClient } from "../../account/business/_components/business-api";

export type HomeWholesaleRailResolved = {
  ctaHref: string;
  cta: string;
  accountHref?: string;
  accountLink?: string;
};

export async function resolveHomeWholesaleRail(
  locale: string,
  labels: {
    ctaApply: string;
    ctaBrowse: string;
    accountLink: string;
  },
): Promise<HomeWholesaleRailResolved> {
  const apply = {
    ctaHref: `/${locale}/account/business`,
    cta: labels.ctaApply,
  };
  const cookieStore = await cookies();
  const supabase = createServerClient(cookieStore);
  const {
    data: { session },
  } = await supabase.auth.getSession();
  const token = session?.access_token;
  if (!token) {
    return apply;
  }
  try {
    const api = createBusinessApiClient(() => token);
    const status = await api.getStatus();
    if (status.eligible) {
      return {
        ctaHref: `/${locale}/supplies`,
        cta: labels.ctaBrowse,
        accountHref: `/${locale}/account/business`,
        accountLink: labels.accountLink,
      };
    }
  } catch {
    return apply;
  }
  return apply;
}
