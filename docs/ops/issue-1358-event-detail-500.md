# Event detail HTTP 500 on staging (#1358)

## Symptom

`GET /{locale}/e/{slug}` returned **500** on staging for public slugs (e.g. launch expo), while the API `GET /events/{slug}` was healthy.

## Root cause

The event detail segment previously exported **`revalidate = 300`** (ISR) and the page called **`cookies()`** for private-event access proofs. In the Next.js 15 App Router production build, that combination triggers **`DYNAMIC_SERVER_USAGE`** at render time (static segment config vs dynamic request APIs), which surfaces as a 500 on Vercel.

This is the same class of failure Next documents for mixing ISR segment config with dynamic functions (`cookies`, `headers`, `searchParams` access patterns).

## Fix (#1380)

- Remove segment `revalidate`; set `export const dynamic = "force-dynamic"` on `apps/customer/app/[locale]/(shop)/e/[slug]/page.tsx`.
- Public event payloads still cache through `fetchEventDetail` `fetch(..., { next: { revalidate: 300 } })` when no private access cookie is present.

## Repo evidence (no staging log export required for re-merge)

| Check                          | Location                                       |
| ------------------------------ | ---------------------------------------------- |
| Segment must be dynamic        | `page.test.tsx` (exports + staging-shaped SSR) |
| Staging-shaped payload renders | `page.test.tsx` (`stagingShapedEvent` fixture) |
| Before/after screenshots       | `docs/ops/screenshots/issue-1358/`             |

## Local repro (optional)

Build and start customer app with production env, hit a public event slug while the old segment still exported `revalidate` alongside `cookies()` — render throws `DYNAMIC_SERVER_USAGE`. After the fix, the same URL is no longer **500** (`dynamic === "force-dynamic"`). Step-by-step + raw logs: `docs/ops/incidents/1358-event-page-500-repro.md` and `docs/ops/incidents/1358-next-start-curl-transcript.txt`.
