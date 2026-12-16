# #1358 — Event detail `/e/[slug]` HTTP 500 (`DYNAMIC_SERVER_USAGE`)

## Symptom

Staging event detail URLs returned **HTTP 500** (generic Next.js error page).

Verified 2026-12-10 (Africa/Harare) against production customer host (fix not deployed yet):

```bash
curl -sI https://www.vergeo5.com/en/e/stg-rv-20260719-launch-expo | head -1
# HTTP/2 500
```

The response body is Next’s branded `500: Internal Server Error` shell (not a handled 404).

Server logs showed:

```
digest: 'DYNAMIC_SERVER_USAGE'
```

## Root cause

The segment exported **`export const revalidate = 300`** (ISR) while the route handler calls **`cookies()`** for private-event access proof. On `next build` + `next start`, Next.js 15.5 serves prerendered ISR shells that cannot call `cookies()`, so the Server Components render throws and the client sees 500.

`fetchEventDetail` still sets `next.revalidate` on its upstream fetch; removing segment `revalidate` does not remove HTTP caching for public slug fetches when no access cookie is sent.

## Local repro (`next build` && `next start`)

1. Temporarily restore `export const revalidate = 300` on  
   `apps/customer/app/[locale]/(shop)/e/[slug]/page.tsx` (remove `export const dynamic = "force-dynamic"`).
2. From `apps/customer`:

```bash
NEXT_PUBLIC_SUPABASE_URL=https://example.supabase.co \
NEXT_PUBLIC_SUPABASE_ANON_KEY=dev \
pnpm exec next build && pnpm exec next start --port 3010
```

3. Request any slug (API may 404; the failure happens before payload rendering):

```bash
curl -s -o /dev/null -w "%{http_code}\n" http://localhost:3010/en/e/fake-slug-test
# 500
```

4. Server stderr (abridged):

```
⨯ [Error: An error occurred in the Server Components render. ...] {
  digest: 'DYNAMIC_SERVER_USAGE'
}
```

5. With **`export const dynamic = "force-dynamic"`** (fix), the same curl is **not 500** — no `DYNAMIC_SERVER_USAGE` in server logs. When the API answers **404**, `fetchEventDetail` returns `{ kind: "not_found" }` and the route renders Next’s not-found page (see `fetch-event.ts`); when the API answers **200**, the event detail renders. Loopback mock proof + staging API proof: `docs/ops/incidents/1358-next-start-curl-transcript.txt` (NEW section). A loopback mock only works with `next dev` (`NODE_ENV=development`); `next start` with `NEXT_PUBLIC_DEPLOYMENT_PLANE=development` fails closed on the API base URL and shows `event-unavailable` without hitting the mock.

Captured in Cloud Agent repro on 2026-12-10 (Next.js 15.5.29). Full unabridged `next start` + `curl` output: `docs/ops/incidents/1358-next-start-curl-transcript.txt`.

## `next build` on fix branch (force-dynamic)

Full log: `docs/ops/incidents/1358-next-build-fix-branch.txt` (customer app, dummy Supabase env, 2026-12-10 Cloud Agent).

Build completes cleanly; the route table includes `/[locale]/e/[slug]` (see log). With `force-dynamic`, `next start` serves `/en/e/<slug>` without `DYNAMIC_SERVER_USAGE` (handled 404 or unavailable when the API is missing the slug; 200 when the API returns an event).

### ISR trade-off (force-dynamic)

Segment `revalidate` is removed, so **the HTML shell is not ISR-cached**. Public event JSON still uses `fetchEventDetail` → `fetch(..., { next: { revalidate: 300 } })` when no private access cookie is present, so upstream API responses remain cached at the data layer. Private-gated views that read `cookies()` always render dynamically (required for access proof).
