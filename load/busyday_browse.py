"""Busy-day browse load test (staging only). Stdlib + httpx; no k6 needed.

Virtual shoppers loop through a weighted discovery journey with think time.
Ramps shopper count in stages and aborts when staging degrades.

  python3 load/busyday_browse.py --base https://api.staging.vergeo5.com \
      --stages 1,3,5,10,20 --stage-seconds 30 --out results.json

Refuses any base URL that is the production API. Read-only (GET) traffic only.
Per-IP discovery limits (60/min) apply to a single load source: 429s are counted
separately and are NOT errors; they show where the limiter binds.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import random
import statistics
import time
from collections import defaultdict

import httpx

PROD_HOSTS = ("api.vergeo5.com",)
TERMS = ["cement", "solar panel", "maize meal", "phone", "fridge", "roofing", "oil", "tank"]


def pct(vals: list[float], q: float) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    return s[min(len(s) - 1, int(len(s) * q))]


class Stats:
    def __init__(self) -> None:
        self.lat: dict[str, list[float]] = defaultdict(list)
        self.codes: dict[str, dict[int, int]] = defaultdict(lambda: defaultdict(int))
        self.exc: dict[str, int] = defaultdict(int)

    def rec(self, name: str, status: int, dt: float) -> None:
        self.codes[name][status] += 1
        if status == 200:
            self.lat[name].append(dt)

    def summary(self) -> dict:
        out: dict = {}
        tot = ok = rl = err = 0
        allok: list[float] = []
        for name, codes in self.codes.items():
            n = sum(codes.values()) + self.exc[name]
            o = codes.get(200, 0)
            r = codes.get(429, 0)
            e = n - o - r
            tot += n
            ok += o
            rl += r
            err += e
            allok += self.lat[name]
            out[name] = {
                "n": n, "ok": o, "429": r, "err": e,
                "p50_ms": round(pct(self.lat[name], 0.5) * 1000),
                "p95_ms": round(pct(self.lat[name], 0.95) * 1000),
            }
        out["_all"] = {
            "n": tot, "ok": ok, "429": rl, "err": err,
            "p50_ms": round(pct(allok, 0.5) * 1000), "p95_ms": round(pct(allok, 0.95) * 1000),
        }
        return out


async def shopper(client: httpx.AsyncClient, stats: Stats, ctx: dict, stop: float) -> None:
    async def get(name: str, path: str) -> None:
        t = time.perf_counter()
        try:
            r = await client.get(path)
            await r.aread()
            stats.rec(name, r.status_code, time.perf_counter() - t)
        except Exception:
            stats.exc[name] += 1

    while time.monotonic() < stop:
        slug = random.choice(ctx["slugs"])
        lid = random.choice(ctx["ids"])
        journey = random.choices(
            ["home", "plp", "pdp", "search"], weights=[30, 30, 25, 15]
        )[0]
        if journey == "home":
            await get("home_feed", "/home/feed")
            await get("discovery_home", "/discovery/home")
        elif journey == "plp":
            await get("categories", "/categories")
            await get("plp", f"/catalog/listings?limit=24&sort={random.choice(['relevance','cheapest','newest'])}")
        elif journey == "pdp":
            await get("pdp_product", f"/products/{slug}")
            await get("pdp_related", f"/products/{slug}/related")
            await get("pdp_comparison", f"/products/{slug}/comparison")
        else:
            term = random.choice(TERMS)
            await get("suggest", f"/search/suggest?q={term[:3]}")
            await get("search", f"/search?q={term}")
        await asyncio.sleep(random.uniform(1.0, 3.0))  # think time


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    ap.add_argument("--stages", default="1,3,5,10")
    ap.add_argument("--stage-seconds", type=int, default=30)
    ap.add_argument("--abort-p95-ms", type=int, default=8000)
    ap.add_argument("--abort-err-rate", type=float, default=0.10)
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    base = a.base.rstrip("/")
    if any(h in base for h in PROD_HOSTS):
        raise SystemExit("refusing: production API")
    limits = httpx.Limits(max_connections=200, max_keepalive_connections=100)
    async with httpx.AsyncClient(base_url=base, timeout=30, limits=limits, http2=False) as client:
        r = await client.get("/catalog/listings?limit=24")
        items = r.json()["items"]
        ctx = {"ids": [i["id"] for i in items], "slugs": sorted({i["product_slug"] for i in items})}
        report = []
        for n in [int(x) for x in a.stages.split(",")]:
            st = Stats()
            stop = time.monotonic() + a.stage_seconds
            t0 = time.monotonic()
            await asyncio.gather(*[shopper(client, st, ctx, stop) for _ in range(n)])
            el = time.monotonic() - t0
            s = st.summary()
            s["_stage"] = {"shoppers": n, "seconds": round(el), "rps": round(s["_all"]["n"] / el, 2)}
            report.append(s)
            al = s["_all"]
            print(f"shoppers={n} rps={s['_stage']['rps']} n={al['n']} ok={al['ok']} 429={al['429']} err={al['err']} p50={al['p50_ms']}ms p95={al['p95_ms']}ms", flush=True)
            non429 = al["n"] - al["429"]
            if al["p95_ms"] > a.abort_p95_ms or (non429 and al["err"] / non429 > a.abort_err_rate):
                print("ABORT: staging degraded", flush=True)
                break
            await asyncio.sleep(5)
    if a.out:
        json.dump(report, open(a.out, "w"), indent=1)


if __name__ == "__main__":
    asyncio.run(main())
