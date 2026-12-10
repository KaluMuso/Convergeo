"""Full RLS isolation matrix: every public table x persona x verb."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from typing import Any

import pytest
from tests.rls.conftest import (
    VERBS,
    Outcome,
    Persona,
    PgConn,
    RoleSession,
    Verb,
)

# ---------------------------------------------------------------------------
# Expectation builders
# ---------------------------------------------------------------------------

PersonaExpectations = dict[Persona, dict[Verb, Outcome]]
TableExpectations = dict[str, PersonaExpectations]


def deny_all() -> dict[Verb, Outcome]:
    return {verb: "deny" for verb in VERBS}


def select_only() -> dict[Verb, Outcome]:
    return {"select": "permit", "insert": "deny", "update": "deny", "delete": "deny"}


def all_permit() -> dict[Verb, Outcome]:
    return {verb: "permit" for verb in VERBS}


def all_but_update_denied() -> dict[Verb, Outcome]:
    """A role may manage rows except where the table ACL withholds UPDATE."""
    return {
        "select": "permit",
        "insert": "permit",
        "update": "deny",
        "delete": "permit",
    }


def malformed_write_probe() -> dict[Verb, Outcome]:
    """A table with valid-row policies but no meaningful DEFAULT VALUES insert."""
    return {"select": "permit", "insert": "deny", "update": "permit", "delete": "permit"}


def select_insert_delete_only() -> dict[Verb, Outcome]:
    return {"select": "permit", "insert": "deny", "update": "deny", "delete": "permit"}


def client_invisible_noop_update() -> PersonaExpectations:
    """No client DML grant, but `UPDATE ... WHERE false` is a no-op probe."""
    return {
        persona: {"select": "deny", "insert": "deny", "update": "permit", "delete": "deny"}
        for persona in Persona
    }


def admin_read_noop_update() -> PersonaExpectations:
    """Admin-read / service-write table without generic update-probe columns (1B rollups).

    authenticated: SELECT grant + admin-only policy (non-admins see zero rows → permit),
    no write grant (insert/delete → deny). anon: no grant. The update probe is a no-op.
    """
    authenticated: dict[Verb, Outcome] = {
        "select": "permit",
        "insert": "deny",
        "update": "permit",
        "delete": "deny",
    }
    anon: dict[Verb, Outcome] = {
        "select": "deny",
        "insert": "deny",
        "update": "permit",
        "delete": "deny",
    }
    return {
        persona: dict(anon if persona is Persona.ANON else authenticated) for persona in Persona
    }


def admin_read_orphan_write_grants() -> dict[Verb, Outcome]:
    """SELECT + all write grants to authenticated, but only an admin SELECT policy.

    Under FORCE RLS the insert is rejected by the missing WITH CHECK policy (42501 ->
    deny); the WHERE-false update/delete probes match zero rows through the missing
    USING policy and raise no error (permit). One-off shape for reconciliation_reports
    (0018), whose write grants to authenticated are effectively dead.
    """
    return {"select": "permit", "insert": "deny", "update": "permit", "delete": "permit"}


def service_write_money_table() -> PersonaExpectations:
    """Ledger, payments, payouts and refunds: clients read their own rows, nobody writes.

    20261115140000 (2026-11 RBAC audit, S1) replaced the M03 `<table>_admin_all` policy
    with an admin SELECT policy and revoked INSERT/UPDATE/DELETE from anon and
    authenticated. Before it, ADMIN was `all_permit()` — an admin browser token could
    fabricate ledger postings through PostgREST — and the other authenticated personas
    reached `UPDATE/DELETE ... WHERE false` as RLS-filtered no-ops. Every client write is
    now a hard permission denial; the API writes as service_role.
    """
    return {
        Persona.ANON: deny_all(),
        Persona.CUSTOMER: select_only(),
        Persona.OTHER_CUSTOMER: select_only(),
        Persona.VENDOR: select_only(),
        Persona.OTHER_VENDOR: select_only(),
        Persona.ADMIN: select_only(),
    }


def public_read_admin_write() -> PersonaExpectations:
    return {
        Persona.ANON: select_only(),
        Persona.CUSTOMER: select_only(),
        Persona.OTHER_CUSTOMER: select_only(),
        Persona.VENDOR: select_only(),
        Persona.OTHER_VENDOR: select_only(),
        Persona.ADMIN: all_permit(),
    }


def service_role_only() -> PersonaExpectations:
    """Tables with GRANT but zero client policies — SELECT returns 0 rows."""
    empty_read = select_only()
    return {persona: empty_read.copy() for persona in Persona}


def client_invisible() -> PersonaExpectations:
    """No GRANT to client roles — permission denied on all verbs."""
    denied = deny_all()
    return {persona: denied.copy() for persona in Persona}


def admin_config_table() -> PersonaExpectations:
    read = select_only()
    return {
        Persona.ANON: deny_all(),
        Persona.CUSTOMER: read,
        Persona.OTHER_CUSTOMER: read,
        Persona.VENDOR: read,
        Persona.OTHER_VENDOR: read,
        Persona.ADMIN: all_permit(),
    }


def admin_read_write() -> PersonaExpectations:
    write: dict[Verb, Outcome] = {
        "select": "permit",
        "insert": "deny",
        "update": "deny",
        "delete": "deny",
    }
    admin = all_permit()
    return {
        Persona.ANON: write,
        Persona.CUSTOMER: write,
        Persona.OTHER_CUSTOMER: write,
        Persona.VENDOR: write,
        Persona.OTHER_VENDOR: write,
        Persona.ADMIN: admin,
    }


# ruff: noqa: E501
EXPECTATIONS: TableExpectations = {
    "addresses": {
        Persona.ANON: {
            "select": "deny",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
    },
    "admin_roles": client_invisible(),
    "analytics_events": {
        # M16-P05: admin-read / service-role-write superset analytics sink. Same
        # shape as funnel_events / search_query_log — authenticated gets a SELECT
        # grant + admin-only RLS policy (non-admins see zero rows → permit), no
        # client insert/update/delete grant (→ deny), anon has no grant (→ deny_all).
        # The analytics_event_stream view is not a base table → no matrix entry.
        Persona.ANON: deny_all(),
        Persona.CUSTOMER: select_only(),
        Persona.OTHER_CUSTOMER: select_only(),
        Persona.VENDOR: select_only(),
        Persona.OTHER_VENDOR: select_only(),
        Persona.ADMIN: select_only(),
    },
    # Convergeo Intelligence 1A-02: v2 raw event log — RLS FORCE, service_role only, no
    # grant to anon/authenticated: select/insert/delete are permission-denied for every
    # persona. The table has none of the generic update-probe columns (id/created_at/…),
    # so the `UPDATE … WHERE false` probe errors on the column, not on privilege — the
    # same harness limitation as intake_field_provenance, hence the noop-update shape.
    "analytics_event_log": client_invisible_noop_update(),
    # Convergeo Intelligence 1A-08: anonymous-session -> customer links. service_role only
    # (no client grant, RLS FORCE); same noop-update probe shape as analytics_event_log.
    "analytics_session_links": client_invisible_noop_update(),
    # Convergeo Intelligence 1B-01: daily rollups — admin read, service_role write. Same
    # grant shape as analytics_events (authenticated SELECT grant + admin-only policy →
    # non-admins see zero rows; no client write grant; anon nothing). Like
    # analytics_event_log, the tables have none of the generic update-probe columns, so
    # the `UPDATE … WHERE false` probe cannot hit a privilege check (noop → permit).
    "analytics_daily_rollup": admin_read_noop_update(),
    "analytics_search_daily": admin_read_noop_update(),
    "analytics_rollup_runs": admin_read_noop_update(),
    # Area-pair pricing (20261122100200). Public names for the area picker
    # (`areas_public_select` USING active, plus admin select). Writes are
    # service_role only. `updated_at` makes the update probe a privilege check.
    "areas": {persona: select_only() for persona in Persona},
    # Directed road-km pairs: authenticated SELECT + admin-only policy
    # (non-admins see zero rows → permit). No client write grant. No generic
    # update-probe column, so `UPDATE … SET id = id WHERE false` errors on the
    # column rather than on privilege → permit.
    "area_distances": admin_read_noop_update(),
    "ask_cache": client_invisible(),
    "ask_spend_monthly": {
        Persona.ANON: deny_all(),
        Persona.CUSTOMER: select_only(),
        Persona.OTHER_CUSTOMER: select_only(),
        Persona.VENDOR: select_only(),
        Persona.OTHER_VENDOR: select_only(),
        Persona.ADMIN: select_only(),
    },
    "ask_usage": {
        Persona.ANON: deny_all(),
        Persona.CUSTOMER: select_only(),
        Persona.OTHER_CUSTOMER: select_only(),
        Persona.VENDOR: select_only(),
        Persona.OTHER_VENDOR: select_only(),
        Persona.ADMIN: select_only(),
    },
    # Ask Vergeo answer log (20261127090000): own-row (or admin) SELECT; no client writes.
    "ask_answers": {
        Persona.ANON: deny_all(),
        Persona.CUSTOMER: select_only(),
        Persona.OTHER_CUSTOMER: select_only(),
        Persona.VENDOR: select_only(),
        Persona.OTHER_VENDOR: select_only(),
        Persona.ADMIN: select_only(),
    },
    # Auditor findings: admin-only SELECT policy; no client writes.
    "ask_answer_findings": {
        Persona.ANON: deny_all(),
        Persona.CUSTOMER: select_only(),
        Persona.OTHER_CUSTOMER: select_only(),
        Persona.VENDOR: select_only(),
        Persona.OTHER_VENDOR: select_only(),
        Persona.ADMIN: select_only(),
    },
    # Ask Vergeo premium flag: own-row (or admin) SELECT; no client write grants.
    "ask_user_tiers": {
        Persona.ANON: deny_all(),
        Persona.CUSTOMER: select_only(),
        Persona.OTHER_CUSTOMER: select_only(),
        Persona.VENDOR: select_only(),
        Persona.OTHER_VENDOR: select_only(),
        Persona.ADMIN: select_only(),
    },
    "audit_log": {
        Persona.ANON: {
            "select": "deny",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "deny",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "deny",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.VENDOR: {
            "select": "deny",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_VENDOR: {
            "select": "deny",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.ADMIN: {
            "select": "deny",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
    },
    "beta_invites": {
        # M16-P09 (0030): admin-read / service-role-write invite table. authenticated
        # gets a SELECT grant + admin-only RLS policy (non-admins run SELECT but see
        # zero rows -> permit); no client insert/update/delete grant (-> deny); anon
        # has no grant (-> deny_all). Redemption goes through the SECURITY DEFINER
        # redeem_beta_invite() function, not a direct table write.
        Persona.ANON: deny_all(),
        Persona.CUSTOMER: select_only(),
        Persona.OTHER_CUSTOMER: select_only(),
        Persona.VENDOR: select_only(),
        Persona.OTHER_VENDOR: select_only(),
        Persona.ADMIN: select_only(),
    },
    "business_buyers": {
        # 0038 buyer-side B2B identity: owner select/insert/update + admin-all, no
        # owner DELETE policy, no anon grant. Same owner-scoped shape as `addresses`:
        # non-owners SELECT own zero rows (permit), DEFAULT VALUES insert trips the
        # owner WITH CHECK / NOT NULL (deny), update/delete are RLS-filtered no-ops
        # (permit); admin passes admin-all then hits NOT NULL on insert (permit).
        Persona.ANON: deny_all(),
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "deny",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "deny",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "deny",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "deny",
        },
        Persona.ADMIN: all_permit(),
    },
    "cart_add_requests": client_invisible(),
    "cart_items": {
        # 0086 (B0-P02a) revoked client INSERT and UPDATE outright: cart line
        # prices are server-derived and service-role-writable only, so every
        # non-admin persona now gets a hard permission denial on both verbs —
        # not an RLS-filtered no-op. SELECT and DELETE keep 0012's posture:
        # anon/owner rows are scoped by the guest-token GUC / ownership, so
        # with no matching row they execute as secure no-ops ("permit").
        # ADMIN goes through the same `authenticated` grant, so admins lose
        # insert/update too — deliberate: support staff may remove lines, but
        # nobody hand-writes a price.
        Persona.ANON: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "permit",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "permit",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "permit",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "permit",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "permit",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "permit",
        },
    },
    "carts": {
        # See cart_items above: anon guest-cart DML is granted but token-scoped,
        # so with no guest token select/update/delete are RLS-filtered no-ops
        # (permit) and insert is denied by the WITH CHECK.
        Persona.ANON: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
    },
    # M17 Vergeo Clips (0076). Public SELECT is filtered to status='published' by
    # policy, so anon gets `permit` (grant exists) and simply sees no draft rows.
    # UPDATE is `deny` for EVERY client persona including admin: migration 0076
    # grants UPDATE only on the editable metadata columns, and the matrix probe
    # targets `updated_at`, which is deliberately not among them. That is the
    # column-level grant doing its job — it is what makes 'counters are not
    # client-writable' structurally true rather than merely policy-enforced.
    # ADMIN insert is `permit` because the admin WITH CHECK passes and the probe
    # then trips NOT NULL on vendor_id, which is not a permission error.
    "video_clips": {
        Persona.ANON: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "permit",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "permit",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "permit",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "permit",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "permit",
        },
    },
    # Links are visible with their published clip. The generic DEFAULT VALUES
    # probe reaches the domain trigger before RLS, so it cannot establish
    # ownership. `test_clip_product_link_writes_are_vendor_owned` supplies a
    # valid clip/listing pair for that policy proof.
    "clip_products": {
        Persona.ANON: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "permit",
            "update": "permit",
            "delete": "permit",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "permit",
            "update": "permit",
            "delete": "permit",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "permit",
            "update": "permit",
            "delete": "permit",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "permit",
            "update": "permit",
            "delete": "permit",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "permit",
            "update": "permit",
            "delete": "permit",
        },
    },
    # No UPDATE grant to any client role at all: a like is created or deleted,
    # never edited. Double-like is impossible by primary key, not by policy.
    "clip_likes": {
        Persona.ANON: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "permit",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "permit",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "permit",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "permit",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "permit",
        },
    },
    # Same shape as likes: insert/delete only, no client UPDATE grant. Hiding a
    # comment is an admin action through the service role, not a client edit.
    "clip_comments": {
        Persona.ANON: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "permit",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "permit",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "permit",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "permit",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "permit",
        },
    },
    # No anon grant: reporting requires an account. A reporter reads only their
    # own report; there is deliberately NO vendor read policy, because showing a
    # vendor who reported them invites retaliation.
    "clip_reports": {
        Persona.ANON: {
            "select": "deny",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
    },
    # Dedupe ledger for the >=3s view rule — service_role only. Per-user view rows
    # are a privacy surface, so no client role can reach the table at all.
    "clip_views": {
        Persona.ANON: {
            "select": "deny",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "deny",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "deny",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.VENDOR: {
            "select": "deny",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_VENDOR: {
            "select": "deny",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.ADMIN: {
            "select": "deny",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
    },
    "clip_spend_monthly": {
        # M17-P08 cost accounting. Admin-readable so the dashboard works; NO
        # client write grant at all — the only write path is the SECURITY
        # DEFINER clip_record_spend function, executable by service_role only.
        Persona.ANON: {
            "select": "deny",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        # `authenticated` has SELECT grant; RLS hides the row from non-admins.
        # A zero-row SELECT is permitted, and explicit visibility tests carry
        # the actual isolation assertion.
        Persona.CUSTOMER: select_only(),
        Persona.OTHER_CUSTOMER: select_only(),
        Persona.VENDOR: select_only(),
        Persona.OTHER_VENDOR: select_only(),
        Persona.ADMIN: select_only(),
    },
    "customer_clip_consents": {
        # Owner reads own row; writes go through the API (service role) only.
        Persona.ANON: deny_all(),
        Persona.CUSTOMER: select_only(),
        Persona.OTHER_CUSTOMER: select_only(),
        Persona.VENDOR: select_only(),
        Persona.OTHER_VENDOR: select_only(),
        Persona.ADMIN: select_only(),
    },
    "customer_clips": {
        # Public SELECT grant with policy filter status=published. No client writes.
        Persona.ANON: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
    },
    "customer_clip_reports": {
        # Insert requires a published clip; the matrix probe is not a valid report row.
        Persona.ANON: deny_all(),
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
    },
    "customer_clip_spend_monthly": {
        Persona.ANON: deny_all(),
        Persona.CUSTOMER: select_only(),
        Persona.OTHER_CUSTOMER: select_only(),
        Persona.VENDOR: select_only(),
        Persona.OTHER_VENDOR: select_only(),
        Persona.ADMIN: select_only(),
    },
    "service_packages": {
        # 20261124090100: public read of active packages on active services;
        # no client write grant — writes go through the vendor API (audited).
        Persona.ANON: select_only(),
        Persona.CUSTOMER: select_only(),
        Persona.OTHER_CUSTOMER: select_only(),
        Persona.VENDOR: select_only(),
        Persona.OTHER_VENDOR: select_only(),
        Persona.ADMIN: select_only(),
    },
    "clip_pilot_vendors": {
        # Clips pilot allowlist (20261124090000). Admin-readable; NO client write
        # grant — the only write path is the audited admin API (service role).
        Persona.ANON: {
            "select": "deny",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: select_only(),
        Persona.OTHER_CUSTOMER: select_only(),
        Persona.VENDOR: select_only(),
        Persona.OTHER_VENDOR: select_only(),
        Persona.ADMIN: select_only(),
    },
    "category_product_policies": {
        # 20260813064106: public taxonomy policy read; writes are admin-policy only
        # but authenticated has SELECT grant only (no client INSERT grant).
        Persona.ANON: select_only(),
        Persona.CUSTOMER: select_only(),
        Persona.OTHER_CUSTOMER: select_only(),
        Persona.VENDOR: select_only(),
        Persona.OTHER_VENDOR: select_only(),
        Persona.ADMIN: select_only(),
    },
    "categories": {
        Persona.ANON: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
    },
    "checkout_groups": {
        Persona.ANON: {
            "select": "deny",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
    },
    "commission_rates": {
        Persona.ANON: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
    },
    "config_audit": {
        Persona.ANON: {
            "select": "deny",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
    },
    # Shadow fee log: service_role writes every row. Authenticated SELECT is
    # admin-only (`delivery_price_shadow_log_admin_select`); non-admins see zero
    # rows → permit. Anon has no grant. `created_at` makes update a privilege
    # check → deny. This is admin-read / service-write, matching the migration;
    # it is not a zero-grant client-invisible table.
    "delivery_price_shadow_log": {
        Persona.ANON: deny_all(),
        Persona.CUSTOMER: select_only(),
        Persona.OTHER_CUSTOMER: select_only(),
        Persona.VENDOR: select_only(),
        Persona.OTHER_VENDOR: select_only(),
        Persona.ADMIN: select_only(),
    },
    "delivery_zones": {
        Persona.ANON: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
    },
    # Courier dispatch v1: admin-only directory (non-admin probes match 0 rows; INSERT hits the admin WITH CHECK).
    "courier_partners": {
        Persona.ANON: {
            "select": "deny",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
    },
    # Courier dispatch v1: admin-only service areas.
    "courier_partner_zones": {
        Persona.ANON: {
            "select": "deny",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
    },
    # Courier dispatch v1: admin SELECT policy only; writes are service-role (no client grant).
    "dispatch_requests": {
        Persona.ANON: {
            "select": "deny",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
    },
    # Logistics phase 1: admin SELECT policy only; writes are service-role.
    "courier_remittances": {
        Persona.ANON: deny_all(),
        **{p: select_only() for p in Persona if p is not Persona.ANON},
    },
    "intercity_rate_cards": {
        Persona.ANON: deny_all(),
        **{p: select_only() for p in Persona if p is not Persona.ANON},
    },
    # Event collaboration: party and admin SELECT only (D1); writes go through the API.
    "event_collab_organiser_prefs": {
        Persona.ANON: deny_all(),
        **{p: select_only() for p in Persona if p is not Persona.ANON},
    },
    "event_collab_requests": {
        Persona.ANON: deny_all(),
        **{p: select_only() for p in Persona if p is not Persona.ANON},
    },
    "event_revenue_splits": {
        Persona.ANON: deny_all(),
        **{p: select_only() for p in Persona if p is not Persona.ANON},
    },
    # Event collaboration audit: append-only, SELECT for parties and admins.
    "event_collab_audit": {
        Persona.ANON: deny_all(),
        **{p: select_only() for p in Persona if p is not Persona.ANON},
    },
    # Courier dispatch v1: trigger-written audit; admin SELECT only.
    "dispatch_request_events": {
        Persona.ANON: {
            "select": "deny",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
    },
    # Courier dispatch v1: handover secrets — no client grant at all (client-invisible).
    "dispatch_handover_codes": {
        Persona.ANON: {
            "select": "deny",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "deny",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "deny",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.VENDOR: {
            "select": "deny",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_VENDOR: {
            "select": "deny",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.ADMIN: {
            "select": "deny",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
    },
    "disputes": {
        Persona.ANON: {
            "select": "deny",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
    },
    "event_categories": {
        # 0036: public SELECT grant + admin_all RLS, but INSERT/UPDATE/DELETE grants
        # are service_role-only. Client personas (incl. admin JWT) may only SELECT;
        # writes fail at GRANT level (not RLS). FORCE already set in 0036.
        Persona.ANON: select_only(),
        Persona.CUSTOMER: select_only(),
        Persona.OTHER_CUSTOMER: select_only(),
        Persona.VENDOR: select_only(),
        Persona.OTHER_VENDOR: select_only(),
        Persona.ADMIN: select_only(),
    },
    "service_categories": {
        # 0092: same grant/RLS posture as event_categories — public read taxonomy,
        # service_role writes; client personas cannot mutate via JWT.
        Persona.ANON: select_only(),
        Persona.CUSTOMER: select_only(),
        Persona.OTHER_CUSTOMER: select_only(),
        Persona.VENDOR: select_only(),
        Persona.OTHER_VENDOR: select_only(),
        Persona.ADMIN: select_only(),
    },
    "event_instances": {
        Persona.ANON: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
    },
    # Event strategy completion (20260813063754): operational tables are
    # service_role-only — REVOKE from anon/authenticated, no client policies.
    "event_access_credentials": client_invisible(),
    "event_team_members": client_invisible(),
    "event_team_invites": client_invisible(),
    "event_reschedules": client_invisible(),
    "event_gmv_reservations": client_invisible(),
    "event_settlement_snapshots": client_invisible(),
    "event_refund_jobs": client_invisible(),
    "event_promo_codes": client_invisible(),
    "event_affiliates": client_invisible(),
    "event_campaigns": client_invisible(),
    "event_checkin_overrides": client_invisible(),
    "event_promo_redemptions": client_invisible(),
    # R02-P13 (D37). Enquiries are private correspondence between exactly two
    # parties, so there is no public read at all: anon has no grant (→ deny even
    # for select), authenticated has a SELECT grant plus a two-party policy
    # (non-parties see zero rows → permit). Writes go through the service-role
    # API, which applies the rate limit, the content screen and the audit trail,
    # so no client write grant exists (→ deny).
    "enquiry_messages": {
        Persona.ANON: {
            "select": "deny",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
    },
    "enquiry_threads": {
        Persona.ANON: {
            "select": "deny",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
    },
    "embedding_jobs": {
        # M06-P01: admin-read / service-role-write embedding queue. authenticated
        # gets a SELECT grant + admin-only RLS policy (non-admins see zero rows →
        # permit); no client write grant and writes are service_role only (→ deny);
        # anon has no grant (→ deny_all). Same shape as analytics_events.
        Persona.ANON: deny_all(),
        Persona.CUSTOMER: select_only(),
        Persona.OTHER_CUSTOMER: select_only(),
        Persona.VENDOR: select_only(),
        Persona.OTHER_VENDOR: select_only(),
        Persona.ADMIN: select_only(),
    },
    "events": {
        Persona.ANON: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
    },
    "feature_flags": {
        Persona.ANON: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
    },
    "flags": {
        Persona.ANON: {
            "select": "deny",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
    },
    "funnel_events": {
        Persona.ANON: deny_all(),
        Persona.CUSTOMER: select_only(),
        Persona.OTHER_CUSTOMER: select_only(),
        Persona.VENDOR: select_only(),
        Persona.OTHER_VENDOR: select_only(),
        Persona.ADMIN: select_only(),
    },
    "fx_rates": {
        Persona.ANON: select_only(),
        Persona.CUSTOMER: select_only(),
        Persona.OTHER_CUSTOMER: select_only(),
        Persona.VENDOR: select_only(),
        Persona.OTHER_VENDOR: select_only(),
        Persona.ADMIN: select_only(),
    },
    "invoice_counters": {
        Persona.ANON: {
            "select": "deny",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
    },
    "invoices": {
        Persona.ANON: {
            "select": "deny",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
    },
    "job_quotes": {
        Persona.ANON: {
            "select": "deny",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "deny",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "deny",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "deny",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "deny",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "deny",
        },
    },
    "jobs": {
        Persona.ANON: {
            "select": "deny",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
    },
    "kyc_records": {
        Persona.ANON: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
    },
    "ledger_accounts": service_write_money_table(),
    "ledger_postings": service_write_money_table(),
    "ledger_transactions": service_write_money_table(),
    # R02-P15. Vendor-scoped listing view aggregates; service-role write only.
    "listing_analytics": {
        Persona.ANON: deny_all(),
        Persona.CUSTOMER: select_only(),
        Persona.OTHER_CUSTOMER: select_only(),
        Persona.VENDOR: select_only(),
        Persona.OTHER_VENDOR: select_only(),
        Persona.ADMIN: select_only(),
    },
    "listing_images": {
        Persona.ANON: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
    },
    "listing_evidence": {
        # Private listing evidence: authenticated SELECT grant + owner/admin policies.
        Persona.ANON: deny_all(),
        Persona.CUSTOMER: select_only(),
        Persona.OTHER_CUSTOMER: select_only(),
        Persona.VENDOR: select_only(),
        Persona.OTHER_VENDOR: select_only(),
        Persona.ADMIN: select_only(),
    },
    "listing_option_groups": {
        Persona.ANON: select_only(),
        Persona.CUSTOMER: select_only(),
        Persona.OTHER_CUSTOMER: select_only(),
        Persona.VENDOR: select_only(),
        Persona.OTHER_VENDOR: select_only(),
        Persona.ADMIN: select_only(),
    },
    "listing_option_values": {
        Persona.ANON: select_only(),
        Persona.CUSTOMER: select_only(),
        Persona.OTHER_CUSTOMER: select_only(),
        Persona.VENDOR: select_only(),
        Persona.OTHER_VENDOR: select_only(),
        Persona.ADMIN: select_only(),
    },
    "listing_specification_snapshots": {
        Persona.ANON: deny_all(),
        Persona.CUSTOMER: select_only(),
        Persona.OTHER_CUSTOMER: select_only(),
        Persona.VENDOR: select_only(),
        Persona.OTHER_VENDOR: select_only(),
        Persona.ADMIN: select_only(),
    },
    # R02-P08. Per-branch stock is publicly READABLE (a customer must be able to
    # see which branch actually has the item) but never client-writable:
    # migration 0081 revokes all and grants only SELECT, so quantities move
    # solely through the service-role claim/release path, which audits them.
    "listing_location_stock": {
        Persona.ANON: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
    },
    "listing_view_dedup": {
        Persona.ANON: deny_all(),
        Persona.CUSTOMER: deny_all(),
        Persona.OTHER_CUSTOMER: deny_all(),
        Persona.VENDOR: deny_all(),
        Persona.OTHER_VENDOR: deny_all(),
        Persona.ADMIN: deny_all(),
    },
    "merch_slots": {
        Persona.ANON: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
    },
    "notification_outbox": {
        Persona.ANON: {
            "select": "deny",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "deny",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "deny",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.VENDOR: {
            "select": "deny",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_VENDOR: {
            "select": "deny",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.ADMIN: {
            "select": "deny",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
    },
    "order_events": {
        Persona.ANON: {
            "select": "deny",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
    },
    "order_item_products": {
        Persona.ANON: {
            "select": "deny",
            "insert": "deny",
            "update": "permit",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "deny",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "deny",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "deny",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "deny",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "deny",
        },
    },
    "order_item_services": {
        Persona.ANON: {
            "select": "deny",
            "insert": "deny",
            "update": "permit",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "deny",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "deny",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "deny",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "deny",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "deny",
        },
    },
    # 20261113071000: per-item stock consumption ledger for cancel-time release.
    # REVOKE ALL from anon/authenticated, service_role only; written by the
    # SECURITY DEFINER release_cancelled_order_stock() trigger and the order path.
    "order_item_stock_consumption": client_invisible(),
    "order_item_tickets": {
        Persona.ANON: {
            "select": "deny",
            "insert": "deny",
            "update": "permit",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "deny",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "deny",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "deny",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "deny",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "deny",
        },
    },
    "order_items": {
        Persona.ANON: {
            "select": "deny",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
    },
    "order_money_gates": {
        # 0059: exclusive escrow-drain mutex. FORCE RLS, zero client policies /
        # grants — service-role / migrations only.
        Persona.ANON: deny_all(),
        Persona.CUSTOMER: deny_all(),
        Persona.OTHER_CUSTOMER: deny_all(),
        Persona.VENDOR: deny_all(),
        Persona.OTHER_VENDOR: deny_all(),
        Persona.ADMIN: deny_all(),
    },
    "orders": {
        Persona.ANON: {
            "select": "deny",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
    },
    "payments": service_write_money_table(),
    "payouts": service_write_money_table(),
    "platform_config": {
        Persona.ANON: {
            "select": "deny",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
    },
    "translation_overrides": {
        # 0053: admin-only RLS policies exist, but the migration never GRANTed
        # anon/authenticated. Client probes (incl. admin JWT) fail at GRANT level.
        # API reads/writes via the connecting/service owner path.
        Persona.ANON: deny_all(),
        Persona.CUSTOMER: deny_all(),
        Persona.OTHER_CUSTOMER: deny_all(),
        Persona.VENDOR: deny_all(),
        Persona.OTHER_VENDOR: deny_all(),
        Persona.ADMIN: deny_all(),
    },
    "product_relations": {
        # 0052 + 0064 FORCE: policies declare public SELECT + admin write, but the
        # migration never GRANTed anon/authenticated/service_role. Client probes
        # therefore fail at GRANT level (deny_all). Trusted API path uses the
        # connecting migration/owner role (or an explicit service-role grant added
        # later) — do not broaden grants in this pebble.
        Persona.ANON: deny_all(),
        Persona.CUSTOMER: deny_all(),
        Persona.OTHER_CUSTOMER: deny_all(),
        Persona.VENDOR: deny_all(),
        Persona.OTHER_VENDOR: deny_all(),
        Persona.ADMIN: deny_all(),
    },
    "products": {
        Persona.ANON: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "permit",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "permit",
            "update": "deny",
            "delete": "deny",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "permit",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "permit",
            "update": "deny",
            "delete": "deny",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "permit",
            "update": "deny",
            "delete": "deny",
        },
    },
    "product_variant_groups": {
        Persona.ANON: select_only(),
        Persona.CUSTOMER: select_only(),
        Persona.OTHER_CUSTOMER: select_only(),
        Persona.VENDOR: select_only(),
        Persona.OTHER_VENDOR: select_only(),
        Persona.ADMIN: select_only(),
    },
    "product_variant_values": {
        Persona.ANON: select_only(),
        Persona.CUSTOMER: select_only(),
        Persona.OTHER_CUSTOMER: select_only(),
        Persona.VENDOR: select_only(),
        Persona.OTHER_VENDOR: select_only(),
        Persona.ADMIN: select_only(),
    },
    "product_variants": {
        Persona.ANON: select_only(),
        Persona.CUSTOMER: select_only(),
        Persona.OTHER_CUSTOMER: select_only(),
        Persona.VENDOR: select_only(),
        Persona.OTHER_VENDOR: select_only(),
        Persona.ADMIN: select_only(),
    },
    "profiles": {
        Persona.ANON: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "deny",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "deny",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "deny",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "deny",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "deny",
        },
    },
    "prohibited_categories": {
        Persona.ANON: {
            "select": "deny",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
    },
    "rate_counters": client_invisible(),
    # Append-only F3 reports: authenticated SELECT is filtered to admins;
    # every client write is revoked, including admin writes.
    "reconciliation_report_versions": {
        Persona.ANON: deny_all(),
        **{persona: select_only() for persona in Persona if persona != Persona.ANON},
    },
    # Financial obligations are service-only; stock history is accessed solely
    # through its reviewed definer RPC. Neither exposes direct client DML.
    "service_payment_obligations": client_invisible(),
    "vendor_stock_operations": client_invisible(),
    "stock_claim_identities": client_invisible(),
    "reconciliation_reports": {
        # M08: daily Lenco-vs-ledger reconciliation. admin-read / service-role-write,
        # but authenticated also holds effectively-dead insert/update/delete grants with
        # no matching write policy. Verified probe outcomes under FORCE RLS: select is
        # admin-only (non-admins see zero rows → permit); insert hits the missing WITH
        # CHECK policy → 42501 (deny); the WHERE-false update/delete probes match zero
        # rows → no error (permit). ADMIN is identical — there is no admin WRITE policy.
        # anon has no grant at all (deny_all).
        Persona.ANON: deny_all(),
        Persona.CUSTOMER: admin_read_orphan_write_grants(),
        Persona.OTHER_CUSTOMER: admin_read_orphan_write_grants(),
        Persona.VENDOR: admin_read_orphan_write_grants(),
        Persona.OTHER_VENDOR: admin_read_orphan_write_grants(),
        Persona.ADMIN: admin_read_orphan_write_grants(),
    },
    "refunds": service_write_money_table(),
    "returns": {
        Persona.ANON: {
            "select": "deny",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
    },
    "review_aggregates": {
        # M15-P02: Bayesian review aggregate — the public star-rating source for
        # cards/PDP. Public read (anon + authenticated); writes are service_role /
        # 0028-trigger only, so every persona (incl. admin) is select-permit and
        # insert/update/delete-deny. Same shape as search_documents.
        Persona.ANON: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
    },
    "reviews": {
        # INSERT probes use a real delivered order item. The owner succeeds;
        # other identities reach the verified-purchase trigger and must receive
        # its exact wrong-owner rejection (never an arbitrary P0001).
        Persona.ANON: deny_all(),
        Persona.CUSTOMER: {**malformed_write_probe(), "insert": "permit"},
        Persona.OTHER_CUSTOMER: {**malformed_write_probe(), "insert": "reject"},
        Persona.VENDOR: {**malformed_write_probe(), "insert": "reject"},
        Persona.OTHER_VENDOR: {**malformed_write_probe(), "insert": "reject"},
        Persona.ADMIN: {**all_permit(), "insert": "reject"},
    },
    # Listing/service RFQ — same two-party read / API-only write posture as enquiries.
    "rfq_messages": {
        Persona.ANON: deny_all(),
        Persona.CUSTOMER: select_only(),
        Persona.OTHER_CUSTOMER: select_only(),
        Persona.VENDOR: select_only(),
        Persona.OTHER_VENDOR: select_only(),
        Persona.ADMIN: select_only(),
    },
    "rfq_threads": {
        Persona.ANON: deny_all(),
        Persona.CUSTOMER: select_only(),
        Persona.OTHER_CUSTOMER: select_only(),
        Persona.VENDOR: select_only(),
        Persona.OTHER_VENDOR: select_only(),
        Persona.ADMIN: select_only(),
    },
    "search_documents": {
        Persona.ANON: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
    },
    "search_query_log": {
        # M06-P06: admin-read / service-role-write query analytics. Same shape as
        # funnel_events — authenticated gets a SELECT grant + admin-only RLS policy
        # (non-admins execute but see zero rows → permit), no client insert/update/
        # delete grant (→ deny), and anon has no grant at all (→ deny_all).
        Persona.ANON: deny_all(),
        Persona.CUSTOMER: select_only(),
        Persona.OTHER_CUSTOMER: select_only(),
        Persona.VENDOR: select_only(),
        Persona.OTHER_VENDOR: select_only(),
        Persona.ADMIN: select_only(),
    },
    "services": {
        Persona.ANON: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
    },
    "service_reviews": {
        # 0054: authenticated CRUD grant + published SELECT policy + author insert
        # + vendor reply update + admin_all. ANON has no table GRANT → deny_all.
        # INSERT probes use the completed job/accepted quote/service-order chain.
        Persona.ANON: deny_all(),
        Persona.CUSTOMER: {**malformed_write_probe(), "insert": "permit"},
        Persona.OTHER_CUSTOMER: {**malformed_write_probe(), "insert": "reject"},
        Persona.VENDOR: {**malformed_write_probe(), "insert": "reject"},
        Persona.OTHER_VENDOR: {**malformed_write_probe(), "insert": "reject"},
        Persona.ADMIN: {**all_permit(), "insert": "reject"},
    },
    "stock_reservations": {
        Persona.ANON: {
            "select": "deny",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
    },
    "synonyms": {
        Persona.ANON: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
    },
    "ticket_transfers": {
        # M10-P07: transfer-to-friend. Only sender (from_user_id) and admin have a
        # SELECT policy; there is no insert/update/delete policy for `authenticated`
        # at all — initiate/cancel/claim are server-controlled transitions executed
        # with the service-role client (see app/routers/ticket_transfer.py). No
        # grant to anon at all, so anon is denied on every verb. Update/delete probes
        # use `WHERE false` (see _update_probe_sql/_probe_delete) so they succeed
        # trivially for any role with a table GRANT — same convention as tickets.
        Persona.ANON: {
            "select": "deny",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
    },
    "ticket_types": {
        Persona.ANON: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
    },
    "ticket_type_instances": {
        # 0048 + 0064 FORCE: public-read + organiser-write + admin-all.
        # ANON may SELECT (published-event) but has no INSERT grant → deny.
        # Authenticated DEFAULT VALUES insert hits the same-event BEFORE INSERT
        # trigger before RLS WITH CHECK ("not on the same event") → permit
        # (non-permission error), matching service_reviews/reviews trigger order.
        # Update/delete WHERE false are RLS-filtered no-ops → permit.
        Persona.ANON: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "permit",
            "update": "permit",
            "delete": "permit",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "permit",
            "update": "permit",
            "delete": "permit",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "permit",
            "update": "permit",
            "delete": "permit",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "permit",
            "update": "permit",
            "delete": "permit",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "permit",
            "update": "permit",
            "delete": "permit",
        },
    },
    "ticket_type_price_tiers": {
        # 0049 group/bulk pricing tiers: same public-read + organiser-write +
        # admin-all shape as ticket_type_instances. ANON/customers/vendors may
        # SELECT (published-event read); insert is RLS-denied for non-admins (owner
        # WITH CHECK fails on the DEFAULT VALUES probe's NULL ticket_type_id);
        # update/delete are RLS-filtered no-ops (probed WHERE false → permit); admin
        # passes admin-all then trips NOT NULL on insert (permit).
        Persona.ANON: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
    },
    "tickets": {
        # Issued by checkout (service-role). ANON has no grant → deny_all.
        # Authenticated DEFAULT VALUES insert hits a BEFORE INSERT / NOT NULL path
        # before a permission error → permit; update/delete WHERE false → permit.
        Persona.ANON: deny_all(),
        Persona.CUSTOMER: malformed_write_probe(),
        Persona.OTHER_CUSTOMER: malformed_write_probe(),
        Persona.VENDOR: malformed_write_probe(),
        Persona.OTHER_VENDOR: malformed_write_probe(),
        Persona.ADMIN: all_permit(),
    },
    "user_recently_viewed": {
        # 0066: owner select/insert/update/delete; admin all. Same owner-scoped
        # probe shape as `addresses` (bare insert denied by WITH CHECK). Anon
        # still has no table grants, but UPDATE ... WHERE false is a PostgreSQL
        # no-op rather than an authorization proof; the effective-grant test
        # below locks that ACL boundary down directly.
        Persona.ANON: {
            "select": "deny",
            "insert": "deny",
            "update": "permit",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.ADMIN: all_permit(),
    },
    "user_roles": {
        # 20261206040000 (#1196): browser roles keep SELECT only (RLS limits the rows);
        # every write is a permission denial, not a silent zero-row success.
        Persona.ANON: deny_all(),
        Persona.CUSTOMER: select_only(),
        Persona.OTHER_CUSTOMER: select_only(),
        Persona.VENDOR: select_only(),
        Persona.OTHER_VENDOR: select_only(),
        Persona.ADMIN: select_only(),
    },
    "user_wishlist": {
        # 0066: owner select/insert/delete. The policy grants admins all
        # operations, but the table ACL deliberately withholds UPDATE from
        # every client role. Policies cannot grant a missing table privilege.
        Persona.ANON: deny_all(),
        Persona.CUSTOMER: select_insert_delete_only(),
        Persona.OTHER_CUSTOMER: select_insert_delete_only(),
        Persona.VENDOR: select_insert_delete_only(),
        Persona.OTHER_VENDOR: select_insert_delete_only(),
        Persona.ADMIN: all_but_update_denied(),
    },
    # R02 (D37). Polymorphic saves for products and events. Same posture as
    # user_wishlist: owner select/insert/delete; no UPDATE grant on the table.
    "user_saves": {
        Persona.ANON: deny_all(),
        Persona.CUSTOMER: select_insert_delete_only(),
        Persona.OTHER_CUSTOMER: select_insert_delete_only(),
        Persona.VENDOR: select_insert_delete_only(),
        Persona.OTHER_VENDOR: select_insert_delete_only(),
        Persona.ADMIN: all_but_update_denied(),
    },
    # #766 home feed / ads (20261108100000) and retention foundations
    # (20261108110000): service-role-only tables. Every client grant is revoked,
    # so every client verb is permission denied (RLS is also FORCEd).
    "home_feed_sections": client_invisible(),
    "ad_placements": client_invisible(),
    "ad_placement_transitions": client_invisible(),
    "ad_placement_daily_stats": client_invisible(),
    # Admin catalog control holds (20261123100000): service-role only.
    "catalog_moderation_holds": client_invisible(),
    # Admin category icon / banner / copy (20261128190000): service-role only.
    "category_presentations": client_invisible(),
    # Service/event slug presentations (20261129180000): service-role only.
    "taxonomy_slug_presentations": client_invisible(),
    "admin_ai_cost_log": client_invisible(),
    "admin_ai_spend_monthly": client_invisible(),
    "ai_assist_spend_monthly": client_invisible(),
    "ai_assist_suggestions": client_invisible(),
    "flash_deals": client_invisible(),
    "product_questions": client_invisible(),
    "product_answers": client_invisible(),
    # #766 retention: owner-only rows (`user_id = auth.uid()` USING + WITH CHECK,
    # no admin bypass). The DEFAULT VALUES insert probe has no owner and is
    # rejected; WHERE-false update/delete probes match zero rows.
    "saved_searches": {
        Persona.ANON: deny_all(),
        Persona.CUSTOMER: malformed_write_probe(),
        Persona.OTHER_CUSTOMER: malformed_write_probe(),
        Persona.VENDOR: malformed_write_probe(),
        Persona.OTHER_VENDOR: malformed_write_probe(),
        Persona.ADMIN: malformed_write_probe(),
    },
    "listing_alert_subscriptions": {
        Persona.ANON: deny_all(),
        Persona.CUSTOMER: malformed_write_probe(),
        Persona.OTHER_CUSTOMER: malformed_write_probe(),
        Persona.VENDOR: malformed_write_probe(),
        Persona.OTHER_VENDOR: malformed_write_probe(),
        Persona.ADMIN: malformed_write_probe(),
    },
    # R02-P15. Vendor-curated storefront collections; public read when active.
    "vendor_storefront_collection_items": {
        Persona.ANON: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
    },
    "vendor_storefront_collections": {
        Persona.ANON: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
    },
    # R02-P14 (D37). A follow is a commerce subscription, not a social graph.
    # Owners read/insert/delete their OWN rows (non-owners match zero rows →
    # permit); anon has no grant at all (→ deny); UPDATE is granted to nobody,
    # because a follow has nothing to amend and leaving it unreachable keeps
    # created_at honest as the moment consent was given. A vendor learns their
    # follower COUNT through vendor_follower_count() and never the identities.
    "vendor_follows": {
        Persona.ANON: {
            "select": "deny",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "permit",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "permit",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "permit",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "permit",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "permit",
        },
    },
    # R02-P12. A licence row carries the licence NUMBER and reviewer notes,
    # neither of which is public, so there is no anon grant at all (→ deny).
    # authenticated has select/insert/update grants gated by owner-or-admin
    # policies (non-owners match zero rows → permit for select/update); insert
    # is denied because the policy pins status to 'pending' AND requires
    # ownership; delete is granted to nobody — a licence is evidence, and
    # evidence is revoked, not erased.
    #
    # The customer-facing surface is the DERIVED badge via
    # vendor_licence_is_valid(), which discloses a boolean and nothing else.
    "vendor_licences": {
        Persona.ANON: {
            "select": "deny",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "deny",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "deny",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "deny",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "deny",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "deny",
        },
    },
    # Protected creation/edit/delete use the authenticated API/service authority;
    # client roles retain filtered availability reads but no direct writes.
    "vendor_listings": {persona: select_only() for persona in Persona},
    "vendor_listing_variants": {
        Persona.ANON: select_only(),
        Persona.CUSTOMER: select_only(),
        Persona.OTHER_CUSTOMER: select_only(),
        Persona.VENDOR: select_only(),
        Persona.OTHER_VENDOR: select_only(),
        Persona.ADMIN: select_only(),
    },
    "vendor_locations": {
        Persona.ANON: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "permit",
        },
    },
    "vendor_quotas": {
        Persona.ANON: {
            "select": "deny",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
    },
    "vendors": {
        Persona.ANON: {
            "select": "permit",
            "insert": "deny",
            "update": "deny",
            "delete": "deny",
        },
        Persona.CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "deny",
        },
        Persona.OTHER_CUSTOMER: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "deny",
        },
        Persona.VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "deny",
        },
        Persona.OTHER_VENDOR: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "deny",
        },
        Persona.ADMIN: {
            "select": "permit",
            "insert": "deny",
            "update": "permit",
            "delete": "deny",
        },
    },
    # ---------------------------------------------------------------------
    # M18 WAHA vendor intake (0073). service_role ONLY — no client GRANT, so
    # every client persona is denied by privilege before RLS is even consulted.
    # The owner/admin policies in the migration are defence-in-depth for the day
    # a client grant is added; they are not reachable from these personas today.
    # ---------------------------------------------------------------------
    "intake_vendor_bindings": client_invisible(),
    "intake_sessions": client_invisible(),
    "intake_messages": client_invisible(),
    "intake_media": client_invisible(),
    "intake_draft_fields": client_invisible(),
    # Direct effective-ACL assertions cover this service-role-only table. Its
    # generic UPDATE has `WHERE false`, so a no-op is not evidence of a grant.
    "intake_field_provenance": client_invisible_noop_update(),
    "intake_events": client_invisible(),
    # M18-P05 (0075). Same posture: a review link is minted and redeemed through
    # the API, never read directly by a client.
    "intake_deep_links": client_invisible(),
    # D3 provider evidence is service-only, including for authenticated admins.
    # Quarantine visibility and replay go through the protected API.
    "webhook_events": client_invisible(),
    "payment_collection_receipts": client_invisible(),
    "payment_collection_exceptions": client_invisible(),
    # Organiser advance undertakings and debts: service_role only (no client grant).
    "organiser_advance_undertakings": client_invisible(),
    "organiser_advance_debts": client_invisible(),
    "cart_merge_receipts": client_invisible(),
    # Notification center (20261113130000). Own-row SELECT; the only client UPDATE
    # grant is the (seen_at, read_at) column pair, so the generic
    # `SET created_at = created_at` probe is denied; no client INSERT/DELETE.
    "in_app_notifications": {
        Persona.ANON: deny_all(),
        **{
            persona: {"select": "permit", "insert": "deny", "update": "deny", "delete": "deny"}
            for persona in (
                Persona.CUSTOMER,
                Persona.OTHER_CUSTOMER,
                Persona.VENDOR,
                Persona.OTHER_VENDOR,
                Persona.ADMIN,
            )
        },
    },
    # Pay at the door (20261115200000): SELECT granted to authenticated behind an
    # admin-only policy (non-admins read zero rows); anon revoked; every write is
    # service-role only (no client INSERT/UPDATE/DELETE grant).
    **{
        table: {
            Persona.ANON: deny_all(),
            **{
                persona: select_only()
                for persona in (
                    Persona.CUSTOMER,
                    Persona.OTHER_CUSTOMER,
                    Persona.VENDOR,
                    Persona.OTHER_VENDOR,
                    Persona.ADMIN,
                )
            },
        }
        for table in (
            "door_payment_sessions",
            "door_payment_attempts",
            "door_payment_exceptions",
        )
    },
    # Convergeo Points (20261117010100): SELECT own rows only (RLS); no client
    # INSERT/UPDATE/DELETE grant — writes only via private.points_* definers.
    "points_ledger": {
        Persona.ANON: deny_all(),
        **{
            persona: {"select": "permit", "insert": "deny", "update": "deny", "delete": "deny"}
            for persona in (
                Persona.CUSTOMER,
                Persona.OTHER_CUSTOMER,
                Persona.VENDOR,
                Persona.OTHER_VENDOR,
                Persona.ADMIN,
            )
        },
    },
    # W8 bundles & offers (20261115120000). Public SELECT of live offers; the
    # owner vendor holds ALL policies and admins a SELECT policy (D1: no admin
    # writes). Non-owners and admins match zero rows on the WHERE-false
    # update/delete probes -> permit; a DEFAULT VALUES insert fails WITH CHECK
    # -> deny. Gift reservations are service-role only.
    "offers": {
        Persona.ANON: select_only(),
        **{
            persona: {"select": "permit", "insert": "deny", "update": "permit", "delete": "permit"}
            for persona in (
                Persona.CUSTOMER,
                Persona.OTHER_CUSTOMER,
                Persona.VENDOR,
                Persona.OTHER_VENDOR,
                Persona.ADMIN,
            )
        },
    },
    "offer_items": {
        Persona.ANON: select_only(),
        **{
            persona: {"select": "permit", "insert": "deny", "update": "permit", "delete": "permit"}
            for persona in (
                Persona.CUSTOMER,
                Persona.OTHER_CUSTOMER,
                Persona.VENDOR,
                Persona.OTHER_VENDOR,
                Persona.ADMIN,
            )
        },
    },
    "offer_gift_reservations": client_invisible(),
    # Unified cart (20261116090000): ticket lines are read by their cart owner
    # (RLS-scoped SELECT); every write is service-role only like cart_items, so
    # client INSERT/UPDATE/DELETE are permission denials. Anon has no grant.
    # Session ticket holds are service-role only.
    "cart_ticket_items": {
        Persona.ANON: deny_all(),
        **{
            persona: {"select": "permit", "insert": "deny", "update": "deny", "delete": "deny"}
            for persona in (
                Persona.CUSTOMER,
                Persona.OTHER_CUSTOMER,
                Persona.VENDOR,
                Persona.OTHER_VENDOR,
                Persona.ADMIN,
            )
        },
    },
    "checkout_ticket_holds": client_invisible(),
    # Web Push delivery queue (20261123090000): service-role only (FORCE RLS, no client grants).
    "web_push_deliveries": client_invisible(),
    # T8 social contacts (20261124120000): SELECT-only grants behind party / owner
    # policies (non-parties read zero rows); no client INSERT/UPDATE/DELETE grant —
    # every write goes through the social SECURITY DEFINER functions. Anon has no grant.
    **{
        table: {
            Persona.ANON: deny_all(),
            **{p: select_only() for p in Persona if p is not Persona.ANON},
        }
        for table in (
            "user_handles",
            "contact_requests",
            "contacts",
            "contact_blocks",
            "chat_threads",
            "chat_messages",
            "phone_discovery",
        )
    },
    # Vendor mobile push devices (pending vendor_devices_barcode): owner-only SELECT on
    # non-secret columns (the token column is not granted); every write is the API's
    # service role. Anon has no grant.
    "device_tokens": {
        Persona.ANON: deny_all(),
        **{p: select_only() for p in Persona if p is not Persona.ANON},
    },
    # Vendor bulk price edit audit (20261129100000): owner SELECT only; every write is the
    # apply_vendor_bulk_price function called by the API's service role.
    "vendor_price_change_batches": {
        Persona.ANON: deny_all(),
        **{p: select_only() for p in Persona if p is not Persona.ANON},
    },
    "vendor_price_change_batch_items": {
        Persona.ANON: deny_all(),
        **{p: select_only() for p in Persona if p is not Persona.ANON},
    },
    # Free events / services (#813): SELECT-only grants with owner, organiser /
    # provider and admin read policies; writes go through the API (service role).
    "event_rsvps": {
        Persona.ANON: deny_all(),
        **{p: select_only() for p in Persona if p is not Persona.ANON},
    },
    "service_free_bookings": {
        Persona.ANON: deny_all(),
        **{p: select_only() for p in Persona if p is not Persona.ANON},
    },
    # Coupons, gift orders, birthdays (#792): SELECT-only grants with owner/admin
    # read policies; every write goes through the API (service role).
    "coupons": {
        Persona.ANON: deny_all(),
        **{p: select_only() for p in Persona if p is not Persona.ANON},
    },
    "promo_budgets": {
        Persona.ANON: deny_all(),
        **{p: select_only() for p in Persona if p is not Persona.ANON},
    },
    "coupon_redemptions": {
        Persona.ANON: deny_all(),
        **{p: select_only() for p in Persona if p is not Persona.ANON},
    },
    "gift_details": {
        Persona.ANON: deny_all(),
        **{p: select_only() for p in Persona if p is not Persona.ANON},
    },
    "profile_birthdays": {
        Persona.ANON: deny_all(),
        **{p: select_only() for p in Persona if p is not Persona.ANON},
    },
    "birthday_greetings": {
        Persona.ANON: deny_all(),
        **{p: select_only() for p in Persona if p is not Persona.ANON},
    },
    # Web Push subscriptions: API writes for the caller; clients read/delete own.
    "web_push_subscriptions": {
        Persona.ANON: deny_all(),
        **{
            persona: {"select": "permit", "insert": "deny", "update": "deny", "delete": "permit"}
            for persona in (
                Persona.CUSTOMER,
                Persona.OTHER_CUSTOMER,
                Persona.VENDOR,
                Persona.OTHER_VENDOR,
                Persona.ADMIN,
            )
        },
    },
    # Vendor plans (20261116110000). Clients read only — active plans, and their
    # OWN assignment/override (row isolation proven in test_vendor_plans_rls.py);
    # every write is API-only (service role + admin audit_log). Anon: no grant.
    **{
        table: {
            Persona.ANON: deny_all(),
            **{
                persona: select_only()
                for persona in (
                    Persona.CUSTOMER,
                    Persona.OTHER_CUSTOMER,
                    Persona.VENDOR,
                    Persona.OTHER_VENDOR,
                    Persona.ADMIN,
                )
            },
        }
        for table in (
            "vendor_plans",
            "vendor_plan_assignments",
            "vendor_plan_overrides",
            # Vendor sourcing hub (20261127100000): owner/admin read, API-only writes.
            "import_requests",
            "import_request_quotes",
        )
    },
    # Shared canonical product photos (20261116110100): public read of ACTIVE
    # products' photos (same visibility as the product); no client writes.
    "product_images": {persona: select_only() for persona in Persona},
    # Multi-branch businesses (20261117000000). Clients read only: owners their
    # OWN businesses / branch evidence / history / staff; duplicate flags are
    # admin-only rows (row isolation in test_multi_branch_rls.py). Every write is
    # API-only (service role + transition_vendor_branch). Anon: no grant.
    **{
        table: {
            Persona.ANON: deny_all(),
            **{
                persona: select_only()
                for persona in (
                    Persona.CUSTOMER,
                    Persona.OTHER_CUSTOMER,
                    Persona.VENDOR,
                    Persona.OTHER_VENDOR,
                    Persona.ADMIN,
                )
            },
        }
        for table in (
            "vendor_businesses",
            "vendor_branch_evidence",
            "vendor_branch_events",
            "vendor_branch_flags",
            "vendor_business_staff",
        )
    },
    # Paid extras (20261117020000): active catalogue readable by signed-in users;
    # owners read their OWN shops' requests/history (isolation in
    # test_plan_limits_extras_rls.py). Writes are API-only; anon: no grant.
    **{
        table: {
            Persona.ANON: deny_all(),
            **{
                persona: select_only()
                for persona in (
                    Persona.CUSTOMER,
                    Persona.OTHER_CUSTOMER,
                    Persona.VENDOR,
                    Persona.OTHER_VENDOR,
                    Persona.ADMIN,
                )
            },
        }
        for table in (
            "vendor_extras",
            "vendor_extras_requests",
            "vendor_extras_request_events",
        )
    },
    # 20261115140200: append-only consent log. Owners read their own rows; the API
    # writes as service_role, so no client holds a write grant.
    "privacy_consents": {
        Persona.ANON: deny_all(),
        Persona.CUSTOMER: select_only(),
        Persona.OTHER_CUSTOMER: select_only(),
        Persona.VENDOR: select_only(),
        Persona.OTHER_VENDOR: select_only(),
        Persona.ADMIN: select_only(),
    },
}


# 20261115140100 (2026-11 RBAC audit, D1): the legacy `admin` role lost its direct
# write policies on 75 tables, and client write grants that no remaining policy can
# use were revoked. Cells written above as literals were flipped in place; the cells
# below come from shared builders, so they are tightened here, one by one. Every
# change moves a cell from permit to deny.
_D1_DENIED_CELLS: tuple[tuple[str, Persona, Verb], ...] = (
    ("business_buyers", Persona.ADMIN, "delete"),
    ("business_buyers", Persona.ADMIN, "insert"),
    ("reviews", Persona.ADMIN, "delete"),
    ("reviews", Persona.CUSTOMER, "delete"),
    ("reviews", Persona.OTHER_CUSTOMER, "delete"),
    ("reviews", Persona.OTHER_VENDOR, "delete"),
    ("reviews", Persona.VENDOR, "delete"),
    ("service_reviews", Persona.ADMIN, "delete"),
    ("service_reviews", Persona.CUSTOMER, "delete"),
    ("service_reviews", Persona.OTHER_CUSTOMER, "delete"),
    ("service_reviews", Persona.OTHER_VENDOR, "delete"),
    ("service_reviews", Persona.VENDOR, "delete"),
    ("tickets", Persona.ADMIN, "delete"),
    ("tickets", Persona.ADMIN, "insert"),
    ("tickets", Persona.ADMIN, "update"),
    ("tickets", Persona.CUSTOMER, "delete"),
    ("tickets", Persona.CUSTOMER, "update"),
    ("tickets", Persona.OTHER_CUSTOMER, "delete"),
    ("tickets", Persona.OTHER_CUSTOMER, "update"),
    ("tickets", Persona.OTHER_VENDOR, "delete"),
    ("tickets", Persona.OTHER_VENDOR, "update"),
    ("tickets", Persona.VENDOR, "delete"),
    ("tickets", Persona.VENDOR, "update"),
    ("user_recently_viewed", Persona.ADMIN, "insert"),
    ("user_saves", Persona.ADMIN, "insert"),
    ("user_wishlist", Persona.ADMIN, "insert"),
)
for _table, _persona, _verb in _D1_DENIED_CELLS:
    assert EXPECTATIONS[_table][_persona][_verb] == "permit", (_table, _persona, _verb)
    EXPECTATIONS[_table][_persona] = {**EXPECTATIONS[_table][_persona], _verb: "deny"}

MATRIX_SUMMARY: Counter[str] = Counter()

_LISTING_PROBE_PRODUCT_ID = "b0000000-0000-0000-0000-000000000001"
_LISTING_PROBE_VENDOR_IDS: dict[Persona, str] = {
    Persona.VENDOR: "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
    Persona.OTHER_VENDOR: "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
}


def _is_permission_denied(result: Any) -> bool:
    if result.ok:
        return False
    if result.sqlstate == "42501":
        return True
    err = (result.error or "").lower()
    return (
        "permission denied" in err
        or "row-level security" in err
        or "violates row-level security" in err
    )


def _probe_select(session: RoleSession, table: str) -> Any:
    return session.execute(f"SELECT 1 FROM public.{table} LIMIT 1")


def _probe_insert(session: RoleSession, table: str) -> Any:
    if table == "vendor_listings":
        return _probe_vendor_listings_insert(session)
    if table == "reviews":
        return _probe_review_insert(session)
    if table == "service_reviews":
        return _probe_service_review_insert(session)
    session.execute("SAVEPOINT rls_probe")
    result = session.execute(f"INSERT INTO public.{table} DEFAULT VALUES RETURNING 1")
    session.execute("ROLLBACK TO SAVEPOINT rls_probe")
    return result


def _probe_review_insert(session: RoleSession) -> Any:
    return session.execute(
        "INSERT INTO public.reviews (id, order_item_id, rating, body) VALUES "
        "('71000000-0000-4000-8000-000000000001', "
        "'c3000000-0000-0000-0000-000000000002', 5, 'RLS probe'); "
        "SELECT id::text || '|' || count(*)::text FROM public.reviews "
        "WHERE id = '71000000-0000-4000-8000-000000000001' GROUP BY id; ROLLBACK"
    )


def _probe_service_review_insert(session: RoleSession) -> Any:
    return session.execute(
        "INSERT INTO public.service_reviews "
        "(id, job_id, provider_vendor_id, customer_id, rating, body) VALUES "
        "('72000000-0000-4000-8000-000000000001', "
        "'f1000000-0000-0000-0000-000000000002', "
        "'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa', "
        "'11111111-1111-1111-1111-111111111111', 5, 'RLS probe'); "
        "SELECT id::text || '|' || count(*)::text FROM public.service_reviews "
        "WHERE id = '72000000-0000-4000-8000-000000000001' GROUP BY id; ROLLBACK"
    )


def _probe_vendor_listings_insert(session: RoleSession) -> Any:
    """Owner insert is granted; DEFAULT VALUES fails on NOT NULL instead of RLS."""
    vendor_id = _LISTING_PROBE_VENDOR_IDS.get(
        session.persona, _LISTING_PROBE_VENDOR_IDS[Persona.VENDOR]
    )
    session.execute("SAVEPOINT rls_probe")
    result = session.execute(
        "INSERT INTO public.vendor_listings "
        f"(vendor_id, product_id, product_class, price_ngwee, condition, stock_mode, status) "
        f"VALUES ('{vendor_id}', '{_LISTING_PROBE_PRODUCT_ID}', 'A', 150000, 'new', "
        "'always_available', 'draft') RETURNING 1"
    )
    session.execute("ROLLBACK TO SAVEPOINT rls_probe")
    return result


def _update_probe_sql(db: PgConn, table: str) -> str:
    if table == "payment_collection_receipts":
        # This receipt table uses payment_id and has no id/created_at.
        # Probe a real column so a missing-column error cannot mask its ACL.
        return f"UPDATE public.{table} SET accepted_at = accepted_at WHERE false"
    col_result = db.run(
        f"""
        SELECT column_name FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = '{table}'
          AND column_name IN (
            'updated_at', 'created_at', 'id', 'series', 'category_key', 'zone_key',
            'key', 'flag', 'tier', 'next_no', 'rate_bps', 'label', 'no'
          )
        ORDER BY CASE column_name
          WHEN 'updated_at' THEN 1
          WHEN 'created_at' THEN 2
          WHEN 'id' THEN 3
          ELSE 4
        END
        LIMIT 1
        """
    )
    if not col_result.ok or not col_result.rows:
        return f"UPDATE public.{table} SET id = id WHERE false"
    col = col_result.rows[0]
    return f"UPDATE public.{table} SET {col} = {col} WHERE false"


def _probe_update(session: RoleSession, table: str) -> Any:
    sql = _update_probe_sql(session.conn, table)
    return session.execute(sql)


def _probe_delete(session: RoleSession, table: str) -> Any:
    return session.execute(f"DELETE FROM public.{table} WHERE false")


def _run_verb(session: RoleSession, table: str, verb: Verb) -> Any:
    if verb == "select":
        return _probe_select(session, table)
    if verb == "insert":
        return _probe_insert(session, table)
    if verb == "update":
        return _probe_update(session, table)
    return _probe_delete(session, table)


def _tables_in_db(db: PgConn) -> list[str]:
    result = db.run(
        """
        SELECT table_name
        FROM information_schema.tables
        WHERE table_schema = 'public' AND table_type = 'BASE TABLE'
        ORDER BY table_name
        """
    )
    assert result.ok, result.error
    return result.rows


def matrix_params(db: PgConn) -> list[tuple[str, Persona, Verb]]:
    tables = _tables_in_db(db)
    params: list[tuple[str, Persona, Verb]] = []
    for table in tables:
        if table not in EXPECTATIONS:
            continue
        for persona in Persona:
            for verb in VERBS:
                params.append((table, persona, verb))
    return params


@pytest.fixture(scope="session")
def matrix_cases(db: PgConn) -> list[tuple[str, Persona, Verb]]:
    return matrix_params(db)


def test_matrix_cell(
    table: str,
    persona: Persona,
    verb: Verb,
    role_factory: Callable[[Persona], RoleSession],
    db: PgConn,
) -> None:
    """Parametrized via pytest_generate_tests."""
    if table not in _tables_in_db(db):
        pytest.skip(f"{table} not present in live schema")
    expected = EXPECTATIONS[table][persona][verb]
    session = role_factory(persona)
    result = _run_verb(session, table, verb)
    denied = _is_permission_denied(result)
    if expected == "permit":
        assert not denied, f"{table}/{persona}/{verb}: expected permit, got {result.error}"
        if table in {"reviews", "service_reviews"} and verb == "insert":
            assert result.ok and len(result.rows) == 1, result.error
            assert result.rows[0].endswith("|1"), result.rows
        MATRIX_SUMMARY["allow"] += 1
    elif expected == "reject":
        expected_message = (
            "review author must be the order customer"
            if table == "reviews"
            else "service review author must be the job customer"
        )
        assert result.sqlstate == "P0001", result.error
        assert expected_message in (result.error or ""), result.error
        MATRIX_SUMMARY["business_reject"] += 1
    else:
        assert denied, f"{table}/{persona}/{verb}: expected deny, query succeeded"
        MATRIX_SUMMARY["deny"] += 1


def test_recently_viewed_owner_write_and_anon_acl(
    db: PgConn,
    as_customer: RoleSession,
    fixture_ids: dict[str, Any],
) -> None:
    """A valid owner row proves the policy; a no-op probe cannot prove grants."""
    customer_id = fixture_ids["users"]["customer_a"]
    product_id = fixture_ids["products"]["phone"]
    try:
        db.run(
            "BEGIN; "
            "DELETE FROM public.user_recently_viewed "
            f"WHERE user_id = '{customer_id}' AND product_id = '{product_id}'; "
            "COMMIT;"
        )

        inserted = as_customer.execute(
            "INSERT INTO public.user_recently_viewed (user_id, product_id) "
            f"VALUES ('{customer_id}', '{product_id}')"
        )
        assert inserted.ok, inserted.error

        updated = as_customer.execute(
            "UPDATE public.user_recently_viewed SET viewed_at = now() "
            f"WHERE user_id = '{customer_id}' AND product_id = '{product_id}'"
        )
        assert updated.ok, updated.error

        acl = db.run(
            "SELECT has_table_privilege('anon', 'public.user_recently_viewed', 'UPDATE')::text "
            "|| '|' || has_table_privilege('authenticated', "
            "'public.user_recently_viewed', 'UPDATE')::text"
        )
        assert acl.ok, acl.error
        assert acl.rows == ["false|true"], acl.rows
    finally:
        db.run(
            "BEGIN; "
            "DELETE FROM public.user_recently_viewed "
            f"WHERE user_id = '{customer_id}' AND product_id = '{product_id}'; "
            "COMMIT;"
        )


def test_wishlist_update_acl_is_withheld_from_all_api_roles(db: PgConn) -> None:
    """The admin policy is intentionally narrower than a table-level GRANT."""
    result = db.run(
        "WITH roles AS ("
        "  SELECT unnest(ARRAY['anon', 'authenticated', 'service_role']) AS role_name"
        ") "
        "SELECT role_name FROM roles "
        "WHERE has_table_privilege(role_name, 'public.user_wishlist', 'UPDATE') "
        "ORDER BY role_name"
    )
    assert result.ok, result.error
    assert result.rows == [], f"user_wishlist UPDATE must stay private: {result.rows}"


def pytest_generate_tests(metafunc: pytest.Metafunc) -> None:
    if "table" in metafunc.fixturenames and "persona" in metafunc.fixturenames:
        cases = [
            (table, persona, verb)
            for table in sorted(EXPECTATIONS.keys())
            for persona in Persona
            for verb in VERBS
        ]
        ids = [f"{t}-{p}-{v}" for t, p, v in cases]
        metafunc.parametrize("table,persona,verb", cases, ids=ids)


def test_matrix_summary(db: PgConn, role_factory: Callable[[Persona], RoleSession]) -> None:
    """Emit allow/deny counts for the implementation report."""
    allow = 0
    deny = 0
    for table in _tables_in_db(db):
        if table not in EXPECTATIONS:
            continue
        for persona in Persona:
            for verb in VERBS:
                expected = EXPECTATIONS[table][persona][verb]
                session = role_factory(persona)
                result = _run_verb(session, table, verb)
                if expected == "permit":
                    assert not _is_permission_denied(result)
                    allow += 1
                elif expected == "reject":
                    assert result.sqlstate == "P0001"
                    deny += 1
                else:
                    assert _is_permission_denied(result)
                    deny += 1
    print(f"\nMATRIX SUMMARY: allow={allow} deny={deny} total={allow + deny}")
    assert allow > 0
    assert deny > 0


# ---------------------------------------------------------------------------
# Cross-tenant headline denials
# ruff: noqa: E501
# ---------------------------------------------------------------------------


def test_cross_vendor_cannot_read_rival_draft_listing(
    as_other_vendor: RoleSession, fixture_ids: dict[str, Any], db: PgConn
) -> None:
    """Non-active listings are owner-only; rival vendors must not see drafts."""
    listing_id = fixture_ids["listings"]["phone_a"]
    db.run(
        "BEGIN; SET LOCAL role service_role; "
        f"UPDATE public.vendor_listings SET status = 'draft' WHERE id = '{listing_id}'; "
        "COMMIT;"
    )
    result = as_other_vendor.execute(
        f"SELECT count(*)::int FROM public.vendor_listings WHERE id = '{listing_id}'"
    )
    assert result.ok
    assert result.rows[0] == "0"
    db.run(
        "BEGIN; SET LOCAL role service_role; "
        f"UPDATE public.vendor_listings SET status = 'active' WHERE id = '{listing_id}'; "
        "COMMIT;"
    )


def test_cross_vendor_cannot_update_rival_listing(
    as_other_vendor: RoleSession, fixture_ids: dict[str, Any], db: PgConn
) -> None:
    listing_a = fixture_ids["listings"]["phone_a"]
    before = db.run(
        f"SELECT price_ngwee::text FROM public.vendor_listings WHERE id = '{listing_a}'"
    )
    result = as_other_vendor.execute(
        f"UPDATE public.vendor_listings SET price_ngwee = 1 WHERE id = '{listing_a}'"
    )
    assert _is_permission_denied(result), result.error
    after = db.run(f"SELECT price_ngwee::text FROM public.vendor_listings WHERE id = '{listing_a}'")
    assert after.rows == before.rows
    assert after.rows[0] != "1"


def test_cross_vendor_cannot_read_rival_payout(
    as_other_vendor: RoleSession, fixture_ids: dict[str, Any]
) -> None:
    payout_a = fixture_ids["payouts"]["vendor_a"]
    result = as_other_vendor.execute(
        f"SELECT count(*)::int FROM public.payouts WHERE id = '{payout_a}'"
    )
    assert result.ok
    assert result.rows[0] == "0"


def test_cross_vendor_cannot_read_rival_quote(
    as_vendor: RoleSession, fixture_ids: dict[str, Any]
) -> None:
    quote_b = fixture_ids["job_quotes"]["quote_b"]
    result = as_vendor.execute(
        f"SELECT count(*)::int FROM public.job_quotes WHERE id = '{quote_b}'"
    )
    assert result.ok
    assert result.rows[0] == "0"


def test_cross_customer_cannot_read_orders(
    as_other_customer: RoleSession, fixture_ids: dict[str, Any]
) -> None:
    order_a = fixture_ids["orders"]["paid"]
    result = as_other_customer.execute(
        f"SELECT count(*)::int FROM public.orders WHERE id = '{order_a}'"
    )
    assert result.ok
    assert result.rows[0] == "0"


def test_cross_customer_cannot_read_payments(
    as_other_customer: RoleSession, fixture_ids: dict[str, Any]
) -> None:
    payment = fixture_ids["payments"]["paid"]
    result = as_other_customer.execute(
        f"SELECT count(*)::int FROM public.payments WHERE id = '{payment}'"
    )
    assert result.ok
    assert result.rows[0] == "0"


def test_cross_customer_cannot_read_invoices(
    as_other_customer: RoleSession, fixture_ids: dict[str, Any]
) -> None:
    invoice = fixture_ids["invoices"]["paid"]
    result = as_other_customer.execute(
        f"SELECT count(*)::int FROM public.invoices WHERE id = '{invoice}'"
    )
    assert result.ok
    assert result.rows[0] == "0"


def test_cross_customer_cannot_read_addresses(
    as_other_customer: RoleSession, fixture_ids: dict[str, Any]
) -> None:
    address = fixture_ids["addresses"]["customer_a_home"]
    result = as_other_customer.execute(
        f"SELECT count(*)::int FROM public.addresses WHERE id = '{address}'"
    )
    assert result.ok
    assert result.rows[0] == "0"


def test_service_role_only_tables_invisible(as_customer: RoleSession) -> None:
    for table in ("notification_outbox", "audit_log", "admin_roles"):
        result = as_customer.execute(f"SELECT 1 FROM public.{table} LIMIT 1")
        assert _is_permission_denied(result), table
    for table in ("user_roles", "stock_reservations"):
        result = as_customer.execute(f"SELECT count(*)::int FROM public.{table}")
        assert result.ok
        assert result.rows[0] == "0", table


def test_forged_admin_without_db_role_denied(db: PgConn) -> None:
    """JWT alone does not grant admin — user_roles row required."""
    customer_uid = "11111111-1111-1111-1111-111111111111"
    claims = (
        f'{{"sub":"{customer_uid}","role":"authenticated",'
        f'"app_metadata":{{"role":"admin"}},"aal":"aal1"}}'
    )
    result = db.run(
        "BEGIN; SET LOCAL ROLE vergeo_rls_tester; SET LOCAL role authenticated; "
        f"DO $$ BEGIN PERFORM set_config('request.jwt.claims', '{claims}', true); END $$; "
        "SELECT count(*)::int FROM public.ledger_accounts; COMMIT;"
    )
    assert result.ok
    assert result.rows[0] == "0"


# ---------------------------------------------------------------------------
# Admin-read / service-write internal tables: row-level isolation.
#
# The parametrized matrix asserts only that a non-admin SELECT raises no
# permission error on these tables — it never proves the admin-only USING policy
# actually *hides the rows*. These two tests seed a real row through the
# service_role (the sole write path), then assert the row is visible to an admin
# yet returns zero rows for the customer, the vendor owner, and an unrelated
# vendor — the positive/negative isolation the matrix leaves implicit — and that
# no non-admin client may write. No policy is changed by these tests.
# ---------------------------------------------------------------------------


def test_embedding_jobs_rows_admin_only_visible(
    as_customer: RoleSession,
    as_vendor: RoleSession,
    as_other_vendor: RoleSession,
    as_admin: RoleSession,
    db: PgConn,
) -> None:
    """embedding_jobs (0022) — admin-read, service-write queue.

    A queued job is visible to admin but hidden from customer / vendor-owner /
    rival-vendor, and no non-admin client may enqueue (no client INSERT grant).
    """
    probe_entity = "e0000000-0000-4000-8000-0000000000e1"
    # Service-role seed = the only write path: inserting a public search_document
    # fires the 0022 enqueue trigger, creating exactly one queued job for the
    # probe entity. Idempotent on the (entity_kind, entity_id) unique key.
    seed = db.run(
        "BEGIN; SET LOCAL role service_role; "
        'SET LOCAL "request.jwt.claims" = \'{"role":"service_role"}\'; '
        "INSERT INTO public.search_documents (entity_kind, entity_id, title, is_public) "
        f"VALUES ('product', '{probe_entity}', 'RLS isolation probe', true) "
        "ON CONFLICT (entity_kind, entity_id) DO NOTHING; "
        "COMMIT;"
    )
    assert seed.ok, seed.error
    where = f"WHERE entity_kind = 'product' AND entity_id = '{probe_entity}'"

    admin = as_admin.execute(f"SELECT count(*)::int FROM public.embedding_jobs {where}")
    assert admin.ok, admin.error
    assert admin.rows[0] == "1"  # positive: admin sees the queued job

    for label, session in (
        ("customer", as_customer),
        ("vendor_owner", as_vendor),
        ("rival_vendor", as_other_vendor),
    ):
        read = session.execute(f"SELECT count(*)::int FROM public.embedding_jobs {where}")
        assert read.ok, f"{label}: {read.error}"  # SELECT permitted (no perm error)
        assert read.rows[0] == "0", label  # negative: the row is invisible

    # negative: a non-admin cannot enqueue — embedding_jobs grants no client write.
    assert _is_permission_denied(_probe_insert(as_customer, "embedding_jobs"))


def test_reconciliation_reports_rows_admin_only_visible(
    as_customer: RoleSession,
    as_vendor: RoleSession,
    as_other_vendor: RoleSession,
    as_admin: RoleSession,
    db: PgConn,
) -> None:
    """reconciliation_reports (0018) — admin-read, service-write.

    A seeded report is visible to admin but hidden from every non-admin persona,
    and a non-admin INSERT is rejected: the authenticated grant has no matching
    WITH CHECK policy under FORCE RLS, so the write trips row-level security.
    """
    probe_date = "1999-12-31"
    seed = db.run(
        "BEGIN; SET LOCAL role service_role; "
        'SET LOCAL "request.jwt.claims" = \'{"role":"service_role"}\'; '
        "INSERT INTO public.reconciliation_reports (report_date) "
        f"VALUES ('{probe_date}') ON CONFLICT (report_date) DO NOTHING; "
        "COMMIT;"
    )
    assert seed.ok, seed.error
    where = f"WHERE report_date = '{probe_date}'"

    admin = as_admin.execute(f"SELECT count(*)::int FROM public.reconciliation_reports {where}")
    assert admin.ok, admin.error
    assert admin.rows[0] == "1"  # positive: admin sees the report

    for label, session in (
        ("customer", as_customer),
        ("vendor_owner", as_vendor),
        ("rival_vendor", as_other_vendor),
    ):
        read = session.execute(f"SELECT count(*)::int FROM public.reconciliation_reports {where}")
        assert read.ok, f"{label}: {read.error}"
        assert read.rows[0] == "0", label  # negative: the report is invisible

    # negative: authenticated holds the grant but no WITH CHECK policy exists.
    assert _is_permission_denied(_probe_insert(as_customer, "reconciliation_reports"))
