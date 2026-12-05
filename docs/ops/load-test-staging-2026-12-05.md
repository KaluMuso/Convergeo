# Staging load test, 5 Dec 2026 (workstream F)

Target: `https://api.staging.vergeo5.com` only. Read-only GET traffic, no logins, no payments, no Lenco.
Source: one cloud container (one IP), script `load/busyday_browse.py` (PR draft on `claude/project-thread-w2jwdn`).
Journeys per shopper (1-3 s think time): home (feed + discovery) 30%, category/PLP 30%, product page (detail + related + comparison) 25%, search (suggest + search) 15%.

## Headline
- **Capacity today: about 3 to 3.5 requests/s total, about 4 browsing shoppers at p95 under 2.5 s, 8 at p95 under 4 s, 12 at p95 4.3 s.** Zero errors and zero rate-limit hits in the mixed run; latency just climbs as load rises (queueing), so staging is saturated, not failing.
- **Next bottleneck: the product-page endpoints** (`/products/{slug}`, `/related`, `/comparison`). They are `async def` handlers that call the blocking Supabase client, so each blocks the API worker's event loop (2 workers). Measured alone at 5 concurrent: product 1.7 rps (p50 3.4 s), comparison 1.0 rps (p50 5.6 s), related 1.1 rps (p50 4.5 s). Cached or lightweight endpoints on the same box do 20 to 40 rps.
- DB and Supabase pool look fine: the cheap DB-backed reads (categories, PLP) hold 19 to 21 rps. I could not see server CPU/pool metrics from here, so "pool is fine" is inferred, not measured.
- Vercel/customer web pages were not load tested (preview is protected and it would load the same API); API only.

## Mixed journey ramp (45 s per stage, 12-run max)
| Shoppers | rps | requests | errors | 429 | p50 | p95 |
|---|---|---|---|---|---|---|
| 2 | 1.29 | 61 | 0 | 0 | 443 ms | 1.27 s |
| 4 | 2.02 | 102 | 0 | 0 | 823 ms | 2.46 s |
| 6 | 2.73 | 139 | 0 | 0 | 926 ms | 3.25 s |
| 8 | 3.02 | 144 | 0 | 0 | 1.48 s | 3.83 s |
| 12 | 3.52 | 179 | 0 | 0 | 2.27 s | 4.31 s |
Earlier smoke run (1-10 shoppers, first script version): rps flattened at about 2.5 and p95 reached 5.9 s at 10 shoppers. Its few errors were my script's invalid sort value (HTTP 400), fixed, not API faults.

## Single endpoint, 5 concurrent for 15 s
| Endpoint | rps | p50 | p95 | note |
|---|---|---|---|---|
| /healthz | 21.7 (1 conc: 7.1) | 189 ms | 599 ms | 38.7 rps at 20 conc; this is also the network floor from here (about 135 ms) |
| /categories | 19.4 | 200 ms | 623 ms | |
| /catalog/listings (PLP) | 20.9 | 211 ms | 411 ms | `s-maxage=30` cache header |
| /discovery/home | 15.5 | 257 ms | 396 ms | **429 on 34% of calls**: 60/min per IP limit working as designed |
| /home/feed | 4.2 | 334 ms | **9.5 s** | big p95 spread: cache-miss refresh stalls other requests |
| /search | 5.0 | 974 ms | 1.7 s | |
| /search/suggest | 6.7 | 739 ms | 1.3 s | |
| /products/{slug} | 1.7 | 3.4 s | 5.1 s | no cache header |
| /products/{slug}/related | 1.1 | 4.5 s | 16 s | |
| /products/{slug}/comparison | 1.0 | 5.6 s | 7.9 s | |

## Findings and recommendations
1. **Fixed in the draft PR:** PDP, related, rails, pickup-locations, comparison and suggest handlers become plain `def`, so FastAPI runs them in its thread pool instead of blocking the event loop. Same pattern as #1114 for the home feed. 94 related tests pass. Expect the PDP family to stop starving other requests; after deploy to staging, re-run `python3 load/busyday_browse.py --base https://api.staging.vergeo5.com --stages 2,4,8,12,20 --stage-seconds 45`.
2. **Add a short public cache header to product detail/related/comparison** (like PLP's `s-maxage=30`). Anonymous product reads are identical for everyone; a CDN or Caddy cache would remove most PDP load on a busy day. Not done here (needs a decision on freshness of price/stock).
3. **Per-IP limits distort single-source tests.** `/discovery/home` and the home feed cap at 60/min per IP, and the key is the last forwarded hop, so one load source cannot exceed it. Real traffic (many IPs) is fine; but shoppers behind one mobile-carrier NAT in Lusaka share an IP and could hit it. Worth a thought before launch.
4. **home feed p95 9.5 s** under 5 concurrent: refresh on a cache miss still blocks others. Worth a look after fix 1.
5. **Box sharing:** the staging API runs on the same Hetzner host as prod, so I kept the ramp small and stopped at 12 shoppers. A larger test (20+ shoppers, or write paths such as cart and checkout with test JWTs and a Lenco stub per `load/README.md`) should be scheduled when prod is quiet, and needs your go-ahead.
6. **Not tested:** checkout, payment writes (20/min per user limit), vendor and admin apps, Vercel pages. No JWTs for load users exist; the existing k6 suite in `load/k6/` needs k6 plus seeded carts.

## Honest limits
Single source IP, about 135 ms network floor, light data (9 listings, 2 sellers), no server-side metrics. Numbers show relative bottlenecks and a floor on capacity, not a precise ceiling.
