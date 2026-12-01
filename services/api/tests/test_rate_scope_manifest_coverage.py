"""Every rate-limit scope the API bumps must be registered in the DB scope manifest.

``public.bump_rate_counter`` raises P0001 ``invalid rate counter scope`` for a scope that is not
in ``private.rate_counter_scope_manifest``. ``reauth_otp_verify`` was used in code but never
registered, which made POST /vendor/payouts/method return 500 on every attempt.
"""

from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
MIGRATIONS = REPO / "supabase" / "migrations"
APP = REPO / "services" / "api" / "app"

_INSERT = re.compile(
    r"insert\s+into\s+private\.rate_counter_scope_manifest\s*(?:\(scope\))?\s*values(.*?)(?:on\s+conflict|;)",
    re.IGNORECASE | re.DOTALL,
)
# `scope="x"` keyword arguments, plus module constants such as `RATE_SCOPE = "x"` or
# `SEND_RATE_SCOPE: Final = "x"` (upper-case names only, so other `scope` variables are skipped).
_LITERAL = re.compile(
    r"""(?:scope\s*=|\b[A-Z_]*SCOPE[A-Z_]*\s*(?::[^=\n]+)?=)\s*["']([a-z0-9_:.\-]+)["']"""
)


def _manifest_scopes() -> set[str]:
    scopes: set[str] = set()
    for path in sorted(MIGRATIONS.glob("*.sql")):
        for match in _INSERT.finditer(path.read_text(encoding="utf-8")):
            scopes.update(re.findall(r"'([a-z0-9_:.\-]+)'", match.group(1)))
    return scopes


def _api_scope_literals() -> dict[str, str]:
    found: dict[str, str] = {}
    for path in sorted(APP.rglob("*.py")):
        for scope in _LITERAL.findall(path.read_text(encoding="utf-8")):
            found.setdefault(scope, str(path.relative_to(REPO)))
    return found


def test_manifest_parsing_sees_known_scopes() -> None:
    manifest = _manifest_scopes()
    assert len(manifest) > 80
    assert "vendor_payout_method_change" in manifest


def test_reauth_otp_verify_is_registered() -> None:
    assert "reauth_otp_verify" in _manifest_scopes()


def test_every_api_rate_scope_is_registered() -> None:
    manifest = _manifest_scopes()
    missing: list[str] = []
    for scope, origin in _api_scope_literals().items():
        if scope in manifest:
            continue
        # Helpers such as job_completion._rate_limit append "_ip" / "_user" to a base scope.
        if f"{scope}_ip" in manifest and f"{scope}_user" in manifest:
            continue
        missing.append(f"{scope} ({origin})")
    assert not missing, (
        "API rate scopes missing from private.rate_counter_scope_manifest "
        "(add them in a migration): " + ", ".join(sorted(missing))
    )
