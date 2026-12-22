// Supabase edge entrypoint. Start the server unconditionally: a deploy made without Docker
// (API bundling) does not set import.meta.main, so the old guard left the hook hanging until
// Auth gave up after 5 s. Tests import ./handler.ts, which never starts a server.
import { handleSendSmsOtp } from "./handler.ts";

Deno.serve((req) => handleSendSmsOtp(req));
