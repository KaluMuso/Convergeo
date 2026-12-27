"""The "new order" message of a paid order says which product and how many."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

import pytest
from app.services.notifications.adapters.base import NoopAdapter
from app.services.notifications.adapters.email import render_email_html
from app.services.notifications.dispatcher import NotificationDispatcher
from app.services.notifications.templates.whatsapp import render_whatsapp_template
from app.services.orders.new_order_details import NEW_ORDER_TEMPLATE, fill_new_order
from app.supabase_client import SupabaseServiceClient
from tests.test_dispatcher import InMemoryOutboxStore

ORDER = "4f7a2c19-0000-4000-8000-000000000001"
ITEM = {"id": "item-1", "qty": 2, "title_snapshot": "Red shirt"}
# What public.apply_prepaid_collection_success queues.
PAID = {"order_id": ORDER, "order_reference": ORDER, "recipient_id": "owner-1"}


class _Rows:
    def __init__(self, data: Any) -> None:
        self.data = data

    def __getattr__(self, _name: str) -> Any:
        return lambda *_args, **_kwargs: self

    def execute(self) -> SimpleNamespace:
        if isinstance(self.data, Exception):
            raise self.data
        return SimpleNamespace(data=self.data)


class _Db:
    def __init__(self, items: Any, links: Any = ()) -> None:
        self.tables = {"order_items": items, "order_item_products": list(links)}
        self.read: list[str] = []

    def table(self, name: str) -> _Rows:
        self.read.append(name)
        return _Rows(self.tables[name])


def _filled(db: _Db, payload: dict[str, Any], template: str = NEW_ORDER_TEMPLATE) -> dict[str, Any]:
    payload = dict(payload)
    fill_new_order(db, template, payload)
    return payload


def test_a_paid_order_gets_its_product_quantity_and_short_number() -> None:
    payload = _filled(_Db([ITEM]), PAID)
    assert payload == {
        **PAID,
        "order_reference": "4F7A2C19",
        "product_title": "Red shirt",
        "quantity": 2,
    }
    # Without this WhatsApp could not build the message, and the email said "1 x your item".
    rendered = render_whatsapp_template(NEW_ORDER_TEMPLATE, {**payload, "to": "+260970000001"})
    assert rendered.body_parameters == ("4F7A2C19", "Red shirt", "2")
    assert "2 x Red shirt" in "".join(render_email_html(NEW_ORDER_TEMPLATE, payload=payload))


def test_several_products_and_a_title_from_the_listing() -> None:
    items = [{**ITEM, "title_snapshot": None}, {"id": "item-2", "qty": 1, "title_snapshot": "Hat"}]
    link = {
        "order_item_id": "item-1",
        "vendor_listings": {"title_override": None, "products": {"name": "Blue jeans"}},
    }
    payload = _filled(_Db(items, [link]), PAID)
    assert (payload["product_title"], payload["quantity"]) == ("Blue jeans +1", 3)


def test_the_free_gift_is_not_the_product_that_is_named() -> None:
    gift = {"id": "item-0", "qty": 1, "title_snapshot": "Free cap", "is_offer_gift": True}
    assert _filled(_Db([gift, ITEM]), PAID)["product_title"] == "Red shirt +1"


def test_a_message_that_has_everything_reads_nothing() -> None:
    cash = {**PAID, "order_reference": "4F7A2C19", "product_title": "Red shirt", "quantity": 2}
    db = _Db([])
    assert _filled(db, cash) == cash
    assert _filled(db, PAID, "order_shipped") == PAID
    assert db.read == []


@pytest.mark.parametrize("items", [[], RuntimeError("the database is down")])
def test_the_message_still_goes_out_when_the_products_cannot_be_read(items: Any) -> None:
    assert _filled(_Db(items), PAID) == {**PAID, "order_reference": "4F7A2C19"}


def test_the_dispatcher_fills_it_in_and_does_not_store_it(monkeypatch: pytest.MonkeyPatch) -> None:
    store = InMemoryOutboxStore()
    queued = store.insert_outbox(
        {
            "dedupe_key": f"order_placed:{ORDER}:email",
            "channel": "email",
            "template": NEW_ORDER_TEMPLATE,
            "payload": dict(PAID),
            "status": "pending",
        }
    )
    assert queued is not None
    others, db = store.table, _Db([ITEM])
    monkeypatch.setattr(
        store, "table", lambda name: db.table(name) if name in db.tables else others(name)
    )
    adapter = NoopAdapter()
    dispatcher = NotificationDispatcher(
        SupabaseServiceClient(store),  # type: ignore[arg-type]
        {"email": adapter},
    )
    asyncio.run(dispatcher.run_batch())
    assert [(row.payload["product_title"], row.payload["quantity"]) for row in adapter.sent] == [
        ("Red shirt", 2)
    ]
    assert "product_title" not in store.outbox[queued["id"]]["payload"]
