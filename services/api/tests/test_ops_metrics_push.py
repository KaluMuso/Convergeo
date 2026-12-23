"""Pure aggregation helpers of the host-side ops metrics push (no docker, no network)."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location(
    "ops_metrics_push",
    Path(__file__).resolve().parents[3] / "infra" / "scripts" / "ops_metrics_push.py",
)
assert _SPEC and _SPEC.loader
m = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(m)


def _line(path: str, status: int, ms: float) -> str:
    row = {"event": "api_request_completed", "path": path, "status_code": status, "duration_ms": ms}
    return "2026-12-11T10:00:00Z " + json.dumps(row)


def test_log_parse_counts_5xx_and_p95_and_skips_health_and_junk() -> None:
    lines = [_line("/cart", 200, float(i)) for i in range(1, 100)]
    lines += [
        _line("/cart", 502, 1000.0),
        _line("/healthz", 500, 9999.0),
        "garbage {not json",
        "no marker",
    ]
    out = m.parse_api_log(lines)
    assert out["requests"] == 100 and out["err5xx"] == 1
    assert out["p95_ms"] == 95.0


def test_log_parse_empty_window_has_no_p95() -> None:
    assert m.parse_api_log([]) == {"requests": 0, "err5xx": 0, "p95_ms": None}


def test_cpu_and_mem_percent() -> None:
    a = "cpu  100 0 100 800 0 0 0 0\n"
    b = "cpu  150 0 150 900 0 0 0 0\n"  # +100 busy, +100 idle
    assert m.cpu_percent_from_proc(a, b) == 50.0
    assert m.cpu_percent_from_proc(a, a) is None
    assert m.mem_percent("MemTotal: 1000 kB\nMemAvailable: 250 kB\n") == 75.0
    assert m.mem_percent("MemTotal: 1000 kB\n") is None


def test_supabase_percentages_from_two_scrapes() -> None:
    def cpu(idle: int, user: int) -> str:
        return (
            f'node_cpu_seconds_total{{cpu="0",mode="idle"}} {idle}\n'
            f'node_cpu_seconds_total{{cpu="0",mode="user"}} {user}\n'
        )

    one = cpu(100, 100)
    two = (
        cpu(130, 170)
        + 'pg_stat_database_numbackends{datname="postgres"} 30\n'
        + "pg_settings_max_connections 60\n"
    )
    assert m.supabase_percentages(one, two) == {"cpu_pct": 70.0, "conn_pct": 50.0}
    assert m.supabase_percentages("", "") == {"cpu_pct": None, "conn_pct": None}
