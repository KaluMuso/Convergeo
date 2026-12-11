#!/usr/bin/env python3
"""Push ops metrics (API p95/5xx, host CPU/mem/disk, Supabase CPU/connections) to n8n.

Run every 5 minutes from cron on the API host (see infra/cron/vergeo5-ops-metrics.cron).
Read-only: reads `docker logs`, /proc and an optional Supabase metrics scrape, then POSTs one
small JSON document to the n8n webhook `ops-host-metrics`. No request paths, no user data, no
secrets leave the host. Standard library only.

Env: OPS_METRICS_URL (default https://n8n.vergeo5.com/webhook/ops-host-metrics),
OPS_METRICS_SECRET (required; sent as X-Ops-Metrics-Secret), API_CONTAINER (default vergeo5-api),
OPS_SUPABASE_URL + OPS_SUPABASE_SECRET_KEY (optional; Supabase Metrics API, basic auth).
"""

from __future__ import annotations

import base64
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from typing import Any

WINDOW = "5m"
IGNORED_PATHS = ("/healthz", "/readyz", "/health")


def parse_api_log(lines: list[str]) -> dict[str, Any]:
    """Aggregate `api_request_completed` JSON lines: request count, 5xx count, p95 ms."""
    durations: list[float] = []
    total = 0
    err5xx = 0
    for line in lines:
        if "api_request_completed" not in line:
            continue
        start = line.find("{")
        if start < 0:
            continue
        try:
            row = json.loads(line[start:])
        except ValueError:
            continue
        if not isinstance(row, dict):
            continue
        path = str(row.get("path") or "")
        if path.startswith(IGNORED_PATHS):
            continue
        try:
            status = int(row.get("status_code"))
            ms = float(row.get("duration_ms"))
        except (TypeError, ValueError):
            continue
        total += 1
        durations.append(ms)
        if status >= 500:
            err5xx += 1
    p95 = None
    if durations:
        durations.sort()
        p95 = durations[max(0, math.ceil(0.95 * len(durations)) - 1)]
    return {"requests": total, "err5xx": err5xx, "p95_ms": None if p95 is None else round(p95, 1)}


def cpu_percent_from_proc(before: str, after: str) -> float | None:
    def parse(text: str) -> tuple[float, float] | None:
        first = text.splitlines()[0].split()
        if first[0] != "cpu":
            return None
        nums = [float(x) for x in first[1:]]
        idle = nums[3] + (nums[4] if len(nums) > 4 else 0.0)
        return idle, sum(nums[:8])

    a, b = parse(before), parse(after)
    if not a or not b or b[1] <= a[1]:
        return None
    return round(100.0 * (1.0 - (b[0] - a[0]) / (b[1] - a[1])), 1)


def mem_percent(meminfo: str) -> float | None:
    vals = {m.group(1): float(m.group(2)) for m in re.finditer(r"^(\w+):\s+(\d+)", meminfo, re.M)}
    if not vals.get("MemTotal") or "MemAvailable" not in vals:
        return None
    return round(100.0 * (1.0 - vals["MemAvailable"] / vals["MemTotal"]), 1)


def _prom_samples(text: str, name: str) -> list[tuple[dict[str, str], float]]:
    out: list[tuple[dict[str, str], float]] = []
    pat = re.compile(r"^" + re.escape(name) + r"(\{[^}]*\})?\s+([-+0-9.eE]+|NaN)\s*$", re.M)
    for m in pat.finditer(text):
        labels = dict(re.findall(r'(\w+)="([^"]*)"', m.group(1) or ""))
        try:
            out.append((labels, float(m.group(2))))
        except ValueError:
            continue
    return out


def supabase_percentages(first: str, second: str) -> dict[str, float | None]:
    """CPU busy % from two scrapes of node_cpu_seconds_total; connections % of max."""

    def cpu_totals(text: str) -> tuple[float, float] | None:
        rows = _prom_samples(text, "node_cpu_seconds_total")
        if not rows:
            return None
        idle = sum(v for lab, v in rows if lab.get("mode") == "idle")
        return idle, sum(v for _lab, v in rows)

    a, b = cpu_totals(first), cpu_totals(second)
    cpu = None
    if a and b and b[1] > a[1]:
        cpu = round(100.0 * (1.0 - (b[0] - a[0]) / (b[1] - a[1])), 1)
    used = sum(v for _l, v in _prom_samples(second, "pg_stat_database_numbackends"))
    mx = _prom_samples(second, "pg_settings_max_connections")
    conn = round(100.0 * used / mx[0][1], 1) if mx and mx[0][1] > 0 else None
    return {"cpu_pct": cpu, "conn_pct": conn}


def _scrape(url: str, key: str) -> str:
    token = base64.b64encode(f"service_role:{key}".encode()).decode()
    req = urllib.request.Request(
        url.rstrip("/") + "/customer/v1/privileged/metrics",
        headers={"Authorization": "Basic " + token},
    )
    with urllib.request.urlopen(req, timeout=20) as resp:  # noqa: S310 - fixed https URL
        return resp.read().decode("utf-8", "replace")


def collect() -> dict[str, Any]:
    container = os.environ.get("API_CONTAINER", "vergeo5-api")
    logs = subprocess.run(  # noqa: S603
        ["docker", "logs", "--since", WINDOW, container],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    api = parse_api_log((logs.stdout + "\n" + logs.stderr).splitlines())
    with open("/proc/stat", encoding="utf-8") as fh:
        before = fh.read()
    time.sleep(5)
    with open("/proc/stat", encoding="utf-8") as fh:
        after = fh.read()
    with open("/proc/meminfo", encoding="utf-8") as fh:
        meminfo = fh.read()
    du = shutil.disk_usage("/")
    host = {
        "cpu_pct": cpu_percent_from_proc(before, after),
        "mem_pct": mem_percent(meminfo),
        "disk_pct": round(100.0 * du.used / du.total, 1),
    }
    supa: dict[str, float | None] = {"cpu_pct": None, "conn_pct": None}
    url, key = os.environ.get("OPS_SUPABASE_URL", ""), os.environ.get("OPS_SUPABASE_SECRET_KEY", "")
    if url and key:
        try:
            first = _scrape(url, key)
            time.sleep(15)
            supa = supabase_percentages(first, _scrape(url, key))
        except Exception:  # noqa: BLE001 - a failed scrape just leaves nulls
            pass
    return {"ts": int(time.time()), "window": WINDOW, "api": api, "host": host, "supabase": supa}


def main() -> int:
    secret = os.environ.get("OPS_METRICS_SECRET", "")
    if not secret:
        print("OPS_METRICS_SECRET is required", file=sys.stderr)
        return 2
    url = os.environ.get("OPS_METRICS_URL", "https://n8n.vergeo5.com/webhook/ops-host-metrics")
    body = json.dumps(collect()).encode()
    req = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={"Content-Type": "application/json", "X-Ops-Metrics-Secret": secret},
    )
    with urllib.request.urlopen(req, timeout=20) as resp:  # noqa: S310 - fixed https URL
        print("pushed", resp.status)
    return 0


if __name__ == "__main__":
    sys.exit(main())
