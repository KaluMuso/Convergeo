"""The customer only ever accepts the price they were shown."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from app.errors import AppError
from app.services.rfq import engagement
from app.services.rfq.engagement import accept_quote
from tests.rls.conftest import PgConn
from tests.test_service_escrow import CUSTOMER_A, _seed_job, _seed_quote
from tests.test_service_escrow import db as db
from tests.test_service_escrow import db_url_env as db_url_env

pytestmark = pytest.mark.usefixtures("db_url_env")
SHOWN = 40_000
REPLACED = 550_000


class _NoClient:
    client: Any = None


def _seed(db: PgConn, amount_ngwee: int) -> tuple[str, str]:
    vendor_id = db.run(
        "SELECT id::text FROM public.vendors "
        f"WHERE status = 'active' AND owner_user_id <> '{CUSTOMER_A}' LIMIT 1"
    ).rows[0]
    job_id, quote_id = str(uuid.uuid4()), str(uuid.uuid4())
    _seed_job(db, job_id=job_id, customer_id=CUSTOMER_A)
    _seed_quote(
        db, quote_id=quote_id, job_id=job_id, vendor_id=vendor_id, amount_ngwee=amount_ngwee
    )
    return job_id, quote_id


def _accept(job_id: str, quote_id: str, shown: int) -> engagement.AcceptResult:
    return accept_quote(
        _NoClient(),
        job_id=job_id,
        quote_id=quote_id,
        customer_id=CUSTOMER_A,
        expected_total_ngwee=shown,
    )


def _nothing_was_booked(db: PgConn, job_id: str) -> bool:
    links = "SELECT count(*)::text FROM public.order_item_services WHERE job_id = "
    return db.run(f"{links}'{job_id}'").rows == ["0"]


def test_a_price_changed_since_the_page_loaded_is_refused(db: PgConn) -> None:
    job_id, quote_id = _seed(db, REPLACED)
    with pytest.raises(AppError) as refused:
        _accept(job_id, quote_id, SHOWN)
    assert (refused.value.code, refused.value.http_status) == ("service.price_changed", 409)
    assert _nothing_was_booked(db, job_id)
    assert _accept(job_id, quote_id, REPLACED).total_job_ngwee == REPLACED


def test_a_price_changed_while_accepting_is_refused(
    db: PgConn, monkeypatch: pytest.MonkeyPatch
) -> None:
    job_id, quote_id = _seed(db, SHOWN)
    load = engagement._load_quote

    def load_then_replace(key: str) -> Any:
        quote = load(key)
        db.run(f"UPDATE public.job_quotes SET amount_ngwee = {REPLACED} WHERE id = '{key}'")
        return quote

    monkeypatch.setattr(engagement, "_load_quote", load_then_replace)
    with pytest.raises(AppError) as refused:
        _accept(job_id, quote_id, SHOWN)
    assert refused.value.code == "service.price_changed"
    assert _nothing_was_booked(db, job_id)
