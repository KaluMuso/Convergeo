import { createServerClient } from "@vergeo/auth/server-client";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";

import { accountLoginRedirect } from "../../../../lib/account-return.server";

/** Bind the server-rendered list to the identity authenticated for its API request. */
export async function getAccountListSession(locale: string) {
  const supabase = createServerClient(await cookies());
  const {
    data: { user },
  } = await supabase.auth.getUser();
  if (!user) redirect(await accountLoginRedirect(locale));

  const {
    data: { session },
  } = await supabase.auth.getSession();
  if (!session?.access_token || session.user.id !== user.id) {
    redirect(await accountLoginRedirect(locale));
  }

  return { accountId: user.id, accessToken: session.access_token };
}
