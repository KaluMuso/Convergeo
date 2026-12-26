# ruff: noqa: E501  (inline SQL statements read better unwrapped)
"""#1368: ``my_contact_requests`` returns only the requests the caller is a party to.

``GET /contacts/requests`` has no id in its path and no owner filter of its own: it
passes the caller's id to this ``security definer`` function, so the scoping is the
function's ``where`` clause and only a real Postgres can prove it. The route half
(which id it passes) is in ``tests/test_cart_and_contact_lists_scoped_to_caller.py``.
"""

from __future__ import annotations

from collections.abc import Generator

import pytest
from tests.rls.conftest import PERSONA_UIDS, Persona, PgConn

ALICE = str(PERSONA_UIDS[Persona.CUSTOMER])
BOB = str(PERSONA_UIDS[Persona.OTHER_CUSTOMER])
CAROL = str(PERSONA_UIDS[Persona.VENDOR])
DAVE = str(PERSONA_UIDS[Persona.OTHER_VENDOR])

FIRST = "c1368000-0000-4000-8000-000000000001"
SECOND = "c1368000-0000-4000-8000-000000000002"
_IDS = f"'{FIRST}', '{SECOND}'"
SERVICE_ROLE = (
    "DO $$ BEGIN PERFORM set_config('request.jwt.claims', '{\"role\":\"service_role\"}', false); "
    "END $$; "
)


@pytest.fixture
def requests_seeded(db: PgConn) -> Generator[PgConn, None, None]:
    """One pending request between Alice and Bob, and one between Carol and Dave."""
    users = f"'{ALICE}', '{BOB}', '{CAROL}', '{DAVE}'"
    result = db.run(
        f"DELETE FROM public.contact_blocks WHERE blocker IN ({users}) AND blocked IN ({users}); "
        f"DELETE FROM public.contact_requests WHERE from_user IN ({users}) AND to_user IN ({users}); "
        "INSERT INTO public.contact_requests (id, from_user, to_user) VALUES "
        f"('{FIRST}', '{ALICE}', '{BOB}'), ('{SECOND}', '{CAROL}', '{DAVE}');"
    )
    assert result.ok, result.error
    yield db
    assert db.run(f"DELETE FROM public.contact_requests WHERE id IN ({_IDS});").ok


def _listing_sql(actor: str | None) -> str:
    argument = f"'{actor}'" if actor else ""
    return (
        "SELECT id::text || '|' || outgoing::text "
        f"FROM public.my_contact_requests({argument}) WHERE id IN ({_IDS}) ORDER BY id;"
    )


@pytest.mark.parametrize(
    ("caller", "expected"),
    [
        (ALICE, [f"{FIRST}|true"]),
        (BOB, [f"{FIRST}|false"]),
        (CAROL, [f"{SECOND}|true"]),
        (DAVE, [f"{SECOND}|false"]),
    ],
    ids=["sender-a", "recipient-a", "sender-b", "recipient-b"],
)
def test_service_call_lists_only_the_actors_requests(
    requests_seeded: PgConn, caller: str, expected: list[str]
) -> None:
    """The way the API calls it: service role, with the caller as ``p_actor``."""
    result = requests_seeded.run(SERVICE_ROLE + _listing_sql(caller))
    assert result.ok, result.error
    assert [row for row in result.rows if row != "DO"] == expected


def test_user_call_lists_only_their_own_requests(requests_seeded: PgConn) -> None:
    """``run_as`` returns only the last row, so the caller here is the one whose row sorts
    first: a leaked second row would replace it."""
    result = requests_seeded.run_as("authenticated", _listing_sql(None), user_id=ALICE)
    assert result.ok, result.error
    assert result.rows == [f"{FIRST}|true"]


def test_user_cannot_list_someone_elses_requests(requests_seeded: PgConn) -> None:
    result = requests_seeded.run_as("authenticated", _listing_sql(ALICE), user_id=CAROL)
    assert not result.ok
    assert "social:actor_mismatch" in (result.error or "")


def test_anon_cannot_call_the_list(requests_seeded: PgConn) -> None:
    result = requests_seeded.run_as("anon", _listing_sql(ALICE))
    assert not result.ok
    assert "permission denied" in (result.error or "")
