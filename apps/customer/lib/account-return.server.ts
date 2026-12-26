import { headers } from "next/headers";

import { accountLoginPath, RETURN_HEADER } from "./account-return";

export async function accountLoginRedirect(locale: string): Promise<string> {
  return accountLoginPath(locale, (await headers()).get(RETURN_HEADER));
}
