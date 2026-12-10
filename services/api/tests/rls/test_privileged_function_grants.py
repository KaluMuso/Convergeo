"""SEC-DB-01 — SECURITY DEFINER EXECUTE grant hardening.

Proves internal trigger guards and backend-only RPCs are not invokable by anon or
authenticated roles, while intentionally public RPCs remain available.
"""

from __future__ import annotations

import pytest
from tests.rls.conftest import PgConn, RoleSession

INTERNAL_TRIGGER_GUARDS: tuple[str, ...] = (
    "clip_products_guard",
    "enquiry_threads_guard",
    "listing_location_stock_guard",
    "rfq_threads_guard",
    "storefront_collection_items_guard",
    "guard_vendor_licence_status_update",
    "guard_dispatch_requests_update",
    "audit_dispatch_requests_status",
    "guard_dispatch_request_events_append_only",
    "guard_stock_location_identity",
)

SERVICE_ROLE_ONLY_RPCS: tuple[tuple[str, str], ...] = (
    ("clip_bump_counter", "NULL::uuid, 'like_count', 1"),
    (
        "clip_record_spend",
        "'2026-08', 0::bigint, 0, 0::bigint, 1000000::bigint",
    ),
    ("reset_clip_kill_switch", "'2026-08'"),
    (
        "customer_clip_bump_counter",
        "NULL::uuid, 1",
    ),
    (
        "customer_clip_record_spend",
        "'2026-08', 0::bigint, 0, 0::bigint, 3000000::bigint",
    ),
    ("reset_customer_clip_kill_switch", "'2026-08'"),
    (
        "transition_customer_clip",
        "NULL::uuid, 'screening', '11111111-1111-1111-1111-111111111111'::uuid, NULL",
    ),
    ("vendor_licence_is_valid", "'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa'::uuid, 'general'"),
)

VENDOR_A = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"


def _client_grantees(db: PgConn, routine_name: str) -> list[str]:
    result = db.run(
        f"""
        SELECT grantee
        FROM information_schema.routine_privileges
        WHERE routine_schema = 'public'
          AND routine_name = '{routine_name}'
          AND privilege_type = 'EXECUTE'
          AND grantee IN ('anon', 'authenticated')
        ORDER BY grantee
        """
    )
    assert result.ok, result.error
    return result.rows


@pytest.mark.parametrize("routine_name", INTERNAL_TRIGGER_GUARDS)
def test_internal_trigger_guards_not_granted_to_clients(
    db: PgConn, routine_name: str
) -> None:
    assert _client_grantees(db, routine_name) == []


@pytest.mark.parametrize("routine_name, _args", SERVICE_ROLE_ONLY_RPCS)
def test_service_role_rpcs_not_granted_to_clients(
    db: PgConn, routine_name: str, _args: str
) -> None:
    assert _client_grantees(db, routine_name) == []


@pytest.mark.parametrize("routine_name, args", SERVICE_ROLE_ONLY_RPCS)
def test_anon_cannot_invoke_service_role_rpcs(
    as_anon: RoleSession, routine_name: str, args: str
) -> None:
    result = as_anon.execute(f"SELECT public.{routine_name}({args})")
    assert not result.ok
    assert result.error is not None
    assert "permission denied" in result.error.lower()


@pytest.mark.parametrize("routine_name, args", SERVICE_ROLE_ONLY_RPCS)
def test_authenticated_cannot_invoke_service_role_rpcs(
    as_customer: RoleSession, routine_name: str, args: str
) -> None:
    result = as_customer.execute(f"SELECT public.{routine_name}({args})")
    assert not result.ok
    assert result.error is not None
    assert "permission denied" in result.error.lower()


def test_anon_cannot_invoke_internal_trigger_guard(as_anon: RoleSession) -> None:
    result = as_anon.execute("SELECT public.enquiry_threads_guard()")
    assert not result.ok
    assert "permission denied" in (result.error or "").lower()


def test_public_is_verified_business_wrapper_removed(db: PgConn) -> None:
    result = db.run(
        """
        SELECT count(*)::text
        FROM pg_proc p
        JOIN pg_namespace n ON n.oid = p.pronamespace
        WHERE n.nspname = 'public'
          AND p.proname = 'is_verified_business'
        """
    )
    assert result.ok, result.error
    assert result.rows == ["0"]


def test_private_is_verified_business_not_client_callable(db: PgConn) -> None:
    result = db.run(
        """
        SELECT grantee
        FROM information_schema.routine_privileges
        WHERE routine_schema = 'private'
          AND routine_name = 'is_verified_business'
          AND privilege_type = 'EXECUTE'
          AND grantee IN ('anon', 'authenticated')
        """
    )
    assert result.ok, result.error
    assert result.rows == []


def test_vendor_licence_is_valid_is_backend_only(
    as_anon: RoleSession, db: PgConn
) -> None:
    """S12: badge is served by the API (service role); clients cannot call the RPC."""
    result = as_anon.execute(
        f"SELECT public.vendor_licence_is_valid('{VENDOR_A}'::uuid, 'general')"
    )
    assert not result.ok
    assert "permission denied" in (result.error or "").lower()
    assert _client_grantees(db, "vendor_licence_is_valid") == []


def test_vendor_licence_is_valid_service_role_keeps_execute(db: PgConn) -> None:
    result = db.run(
        "SELECT has_function_privilege('service_role', "
        "'public.vendor_licence_is_valid(uuid, text)', 'EXECUTE')"
    )
    assert result.ok, result.error
    assert result.rows == ["t"]


RLS_HELPERS: tuple[tuple[str, str], ...] = (
    ("clip_vendor_in_pilot", f"'{VENDOR_A}'::uuid"),
    ("product_class_customer_released", "'A'"),
)


@pytest.mark.parametrize("routine, args", RLS_HELPERS)
def test_rls_helpers_are_not_public_rpcs(
    as_anon: RoleSession, as_customer: RoleSession, db: PgConn, routine: str, args: str
) -> None:
    """Advisor fix: the public RPC surface is closed for anon and authenticated."""
    for session in (as_anon, as_customer):
        result = session.execute(f"SELECT public.{routine}({args})")
        assert not result.ok
        assert "permission denied" in (result.error or "").lower()
    assert _client_grantees(db, routine) == []
    result = db.run(
        f"SELECT has_function_privilege('service_role', "
        f"(SELECT p.oid FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
        f"WHERE n.nspname = 'public' AND p.proname = '{routine}'), 'EXECUTE')"
    )
    assert result.ok, result.error
    assert result.rows == ["t"]


@pytest.mark.parametrize("routine, args", RLS_HELPERS)
def test_private_rls_helpers_stay_callable_by_clients(
    as_anon: RoleSession, as_customer: RoleSession, routine: str, args: str
) -> None:
    """The policies call the private twins as the querying role, so EXECUTE must remain."""
    for session in (as_anon, as_customer):
        result = session.execute(f"SELECT private.{routine}({args})")
        assert result.ok, result.error


def test_anon_direct_reads_still_work_after_helper_move(as_anon: RoleSession) -> None:
    """The seven policies must still evaluate for anon (no 'permission denied for function')."""
    for table in (
        "vendor_listings",
        "vendor_listing_variants",
        "listing_option_groups",
        "listing_option_values",
        "video_clips",
    ):
        result = as_anon.execute(f"SELECT count(*) FROM public.{table}")
        assert result.ok, f"{table}: {result.error}"


def test_no_policy_references_the_public_helpers(db: PgConn) -> None:
    result = db.run(
        """
        SELECT count(*) FROM pg_policies
        WHERE coalesce(qual, '') || ' ' || coalesce(with_check, '')
              ~ '(^|[^.a-z_])(public\\.)?(clip_vendor_in_pilot|product_class_customer_released)\\('
        """
    )
    assert result.ok, result.error
    assert result.rows == ["0"]


@pytest.mark.parametrize(
    "schema, routine",
    [
        ("private", "points_ledger_append_only"),
        ("public", "guard_rate_counters_mutation"),
        ("public", "vendor_listings_made_in_zambia_guard"),
    ],
)
def test_s12_functions_have_pinned_search_path(
    db: PgConn, schema: str, routine: str
) -> None:
    result = db.run(
        f"""
        SELECT coalesce(array_to_string(p.proconfig, ','), '')
        FROM pg_proc p
        JOIN pg_namespace n ON n.oid = p.pronamespace
        WHERE n.nspname = '{schema}' AND p.proname = '{routine}'
        """
    )
    assert result.ok, result.error
    assert result.rows
    assert "search_path=" in result.rows[0]


def test_vendor_follower_count_authenticated_only(
    as_anon: RoleSession, as_vendor: RoleSession
) -> None:
    denied = as_anon.execute(
        f"SELECT public.vendor_follower_count('{VENDOR_A}'::uuid)"
    )
    assert not denied.ok
    assert "permission denied" in (denied.error or "").lower()

    allowed = as_vendor.execute(
        f"SELECT public.vendor_follower_count('{VENDOR_A}'::uuid)"
    )
    assert allowed.ok, allowed.error


def test_has_role_delegator_still_callable_by_anon(as_anon: RoleSession) -> None:
    """RLS policies evaluate has_role; public wrapper is SECURITY INVOKER (60200)."""
    result = as_anon.execute("SELECT public.has_role('admin')")
    assert result.ok, result.error
    assert result.rows == ["f"]


def test_listing_line_total_ngwee_search_path_pinned(db: PgConn) -> None:
    result = db.run(
        """
        SELECT coalesce(array_to_string(p.proconfig, ','), '')
        FROM pg_proc p
        JOIN pg_namespace n ON n.oid = p.pronamespace
        WHERE n.nspname = 'public'
          AND p.proname = 'listing_line_total_ngwee'
        """
    )
    assert result.ok, result.error
    assert result.rows
    assert "search_path=public" in result.rows[0]
