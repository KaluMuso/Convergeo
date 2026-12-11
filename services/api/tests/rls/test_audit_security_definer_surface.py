"""Drift guard: public SECURITY DEFINER routines callable by browser roles.

Complements ``test_privileged_function_grants.py`` (named internals) by scanning the
live catalogue. Any new migration that re-grants EXECUTE to anon/authenticated on an
internal definer must update the allowlists here or fail CI.
"""

from __future__ import annotations

from tests.rls.conftest import PgConn

# Documented public RPC / discovery surface (see 20260815194500 and follow-ons).
_AUTHENTICATED_PUBLIC_DEFINER_PRONAMES: frozenset[str] = frozenset({
    "block_user",
    "branch_min_sibling_distance_m",
    "expand_search_terms",
    "geo_distance_m",
    "lookup_handle_card",
    "multi_branch_enabled",
    "my_contact_requests",
    "normalize_zm_msisdn",
    "remove_contact",
    "respond_contact_request",
    "search_rrf",
    "send_chat_message",
    "send_contact_request",
    "set_my_handle",
    "unblock_user",
    "vendor_follower_count",
})


def _public_definer_client_execute(db: PgConn, grantee: str) -> list[str]:
    result = db.run(
        f"""
        SELECT p.proname
        FROM pg_proc p
        JOIN pg_namespace n ON n.oid = p.pronamespace
        WHERE n.nspname = 'public'
          AND p.prosecdef
          AND has_function_privilege('{grantee}', p.oid, 'EXECUTE')
        ORDER BY 1
        """
    )
    assert result.ok, result.error
    return result.rows


def test_anon_has_no_execute_on_public_security_definer(db: PgConn) -> None:
    assert _public_definer_client_execute(db, "anon") == []


def test_authenticated_public_security_definer_execute_matches_allowlist(db: PgConn) -> None:
    live = set(_public_definer_client_execute(db, "authenticated"))
    unexpected = sorted(live - _AUTHENTICATED_PUBLIC_DEFINER_PRONAMES)
    assert not unexpected, (
        "New authenticated EXECUTE on public SECURITY DEFINER — add to allowlist if "
        f"intentional, else revoke in a migration: {unexpected}"
    )


def test_service_role_only_definers_not_granted_to_clients(db: PgConn) -> None:
    """Spot-check high-risk RPCs stay backend-only after migrations re-apply CREATE OR REPLACE."""
    for routine in (
        "moderate_catalog_entity",
        "deactivate_admin_account",
        "clip_bump_counter",
        "vendor_licence_is_valid",
        "guard_rate_counters_mutation",
    ):
        for grantee in ("anon", "authenticated"):
            result = db.run(
                f"""
                SELECT count(*)::int
                FROM information_schema.routine_privileges
                WHERE routine_schema = 'public'
                  AND routine_name = '{routine}'
                  AND privilege_type = 'EXECUTE'
                  AND grantee = '{grantee}'
                """
            )
            assert result.ok and result.rows == ["0"], f"{grantee} may not execute {routine}"