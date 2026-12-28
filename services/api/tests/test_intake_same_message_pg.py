"""Two copies of one WhatsApp message arriving together, on a real database.

WAHA may deliver a message again while the first delivery is still being handled. Both must
end well: one session, one message, one audit row, no error.
Skipped when no Postgres is reachable.
"""

from __future__ import annotations

import threading
import uuid
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from app.services.intake import sessions, state_machine
from tests.rls.conftest import (
    PgConn,
    apply_migrations,
    reset_public_schema_for_migrations,
    resolve_db_url,
    schema_ready,
    seed_matrix_fixtures,
)


@pytest.fixture(scope="module")
def db() -> Generator[PgConn, None, None]:
    url = resolve_db_url()
    conn = PgConn(url)
    if not conn.run("SELECT 1").ok:
        pytest.skip(f"Postgres not reachable at {url}")
    if not schema_ready(conn):
        reset_public_schema_for_migrations(conn)
        apply_migrations(conn)
    seed_matrix_fixtures(conn)
    yield conn


@pytest.fixture(autouse=True)
def audit(db: PgConn, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Real database for the message; the two REST calls around it are stand-ins."""
    monkeypatch.setenv("SUPABASE_DB_URL", db.dsn)
    recorded: list[str] = []

    def record(_client: Any, *, provider_event_id: str, **_rest: Any) -> dict[str, Any]:
        recorded.append(provider_event_id)
        return {}

    monkeypatch.setattr(state_machine, "load_session", lambda _client, sid: {"id": sid})
    monkeypatch.setattr(state_machine, "record_ingestion", record)
    return recorded


def _value(db: PgConn, sql: str) -> str:
    result = db.run(sql)
    assert result.ok, result.error
    return result.rows[-1]


@pytest.fixture()
def sender(db: PgConn) -> Generator[sessions.VerifiedSender, None, None]:
    vendor_id = _value(db, "SELECT id::text FROM public.vendors ORDER BY id LIMIT 1;")
    binding_id = str(uuid.uuid4())
    _value(
        db,
        f"""
        INSERT INTO public.intake_vendor_bindings (id, vendor_id, msisdn, consent_source)
        VALUES ('{binding_id}', '{vendor_id}', '260970000001', 'vendor_app') RETURNING id::text;
        """,
    )
    yield sessions.VerifiedSender(vendor_id=vendor_id, binding_id=binding_id)
    assert db.run(
        f"DELETE FROM public.intake_sessions WHERE binding_id = '{binding_id}';"
        f"DELETE FROM public.intake_vendor_bindings WHERE id = '{binding_id}';"
    ).ok


def _counts(db: PgConn, sender: sessions.VerifiedSender) -> tuple[int, int]:
    mine = f"SELECT id FROM public.intake_sessions WHERE binding_id = '{sender.binding_id}'"
    return (
        int(_value(db, f"SELECT count(*) FROM ({mine}) s;")),
        int(
            _value(db, f"SELECT count(*) FROM public.intake_messages WHERE session_id IN ({mine});")
        ),
    )


def _together(sender: sessions.VerifiedSender, message_ids: list[str]) -> list[str]:
    gate = threading.Barrier(len(message_ids))

    def deliver(message_id: str) -> str:
        gate.wait(timeout=10)
        saved = sessions.record_inbound(
            object(),  # type: ignore[arg-type]
            sender=sender,
            provider_message_id=message_id,
            raw_excerpt="Fridge, 12' cable, K3,500",
        )
        return str(saved["id"])

    with ThreadPoolExecutor(len(message_ids)) as pool:
        return list(pool.map(deliver, message_ids))


@pytest.mark.parametrize("_round", range(5))
def test_two_copies_of_one_message_are_saved_once(
    db: PgConn, sender: sessions.VerifiedSender, audit: list[str], _round: int
) -> None:
    message_id = f"wamid.{uuid.uuid4()}"

    first, second = _together(sender, [message_id, message_id])

    assert first == second
    assert _counts(db, sender) == (1, 1)
    assert audit == [message_id]


@pytest.mark.parametrize("_round", range(5))
def test_two_different_messages_share_one_session(
    db: PgConn, sender: sessions.VerifiedSender, audit: list[str], _round: int
) -> None:
    ids = [f"wamid.{uuid.uuid4()}", f"wamid.{uuid.uuid4()}"]

    first, second = _together(sender, ids)

    assert first == second
    assert _counts(db, sender) == (1, 2)
    assert sorted(audit) == sorted(ids)


def test_a_late_copy_stays_with_its_closed_session(
    db: PgConn, sender: sessions.VerifiedSender
) -> None:
    [saved] = _together(sender, ["wamid.late"])
    _value(
        db,
        f"UPDATE public.intake_sessions SET status = 'expired' WHERE id = '{saved}' "
        "RETURNING id::text;",
    )

    assert _together(sender, ["wamid.late"]) == [saved]
    assert _counts(db, sender) == (1, 1)
    assert _together(sender, ["wamid.next"]) != [saved]


def test_text_is_stored_as_written_and_a_failed_save_leaves_nothing(
    db: PgConn, sender: sessions.VerifiedSender
) -> None:
    text = "Shop's 50% \\ offer\n'); DROP TABLE x; --"
    sessions.record_inbound(
        object(),  # type: ignore[arg-type]
        sender=sender,
        provider_message_id="wamid.text",
        raw_excerpt=text + "\x00\ud83d",  # and half an emoji
    )
    stored = _value(
        db,
        "SELECT encode(convert_to(raw_excerpt, 'UTF8'), 'hex') FROM public.intake_messages "
        "WHERE provider_message_id = 'wamid.text';",
    )
    assert bytes.fromhex(stored).decode() == text + "?"

    unknown = sessions.VerifiedSender(vendor_id=sender.vendor_id, binding_id=str(uuid.uuid4()))
    _value(
        db,
        "UPDATE public.intake_sessions SET status = 'expired' "
        f"WHERE binding_id = '{sender.binding_id}' RETURNING id::text;",
    )
    with pytest.raises(RuntimeError, match="could not be saved") as error:
        sessions.record_inbound(
            object(),  # type: ignore[arg-type]
            sender=unknown,
            provider_message_id="wamid.broken",
            raw_excerpt="private words",
        )
    assert "private words" not in str(error.value)
    assert (
        _value(
            db,
            "SELECT count(*) FROM public.intake_messages "
            "WHERE provider_message_id = 'wamid.broken';",
        )
        == "0"
    )
