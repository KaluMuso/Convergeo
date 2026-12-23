"""'You may also like': only real, visible, in-stock picks; never padded; never throws."""

from __future__ import annotations

from typing import Any

import pytest
from app.services.notifications.adapters.email import render_email_html
from app.services.notifications.email_blocks import build_recommendations_html
from app.services.orders import email_recommendations as rec
from app.services.orders import events as order_events


class _Resp:
    def __init__(self, data: Any) -> None:
        self.data = data


class _Query:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self._rows = rows

    def select(self, *_a: Any) -> _Query:
        return self

    def eq(self, column: str, value: Any) -> _Query:
        self._rows = [r for r in self._rows if str(r.get(column)) == str(value)]
        return self

    def in_(self, column: str, values: list[Any]) -> _Query:
        wanted = {str(v) for v in values}
        self._rows = [r for r in self._rows if str(r.get(column)) in wanted]
        return self

    def limit(self, n: int) -> _Query:
        self._rows = self._rows[:n]
        return self

    def execute(self) -> _Resp:
        return _Resp(self._rows)


class _Client:
    def __init__(self, tables: dict[str, list[dict[str, Any]]]) -> None:
        self.tables = tables

    def table(self, name: str) -> _Query:
        return _Query(list(self.tables.get(name, [])))


def _listing(i: int, **over: Any) -> dict[str, Any]:
    row = {
        "id": f"l{i}",
        "vendor_id": "v1",
        "product_id": f"p{i}",
        "title_override": f"Thing {i}",
        "price_ngwee": 8000,
        "compare_at_ngwee": 10000,
        "stock_mode": "tracked",
        "stock_qty": 5,
        "wholesale": False,
        "status": "active",
    }
    row.update(over)
    return row


def _world(n: int = 7) -> _Client:
    listings = [_listing(0)] + [_listing(i) for i in range(1, n + 1)]
    return _Client(
        {
            "orders": [{"id": "o1", "vendor_id": "v1"}],
            "order_items": [{"id": "i1", "order_id": "o1"}],
            "order_item_products": [{"order_item_id": "i1", "listing_id": "l0"}],
            "vendor_listings": listings,
            "products": [
                {
                    "id": f"p{i}",
                    "name": f"Prod {i}",
                    "slug": f"prod-{i}",
                    "category_id": "c1",
                    "status": "active",
                }
                for i in range(0, n + 1)
            ],
            "listing_images": [
                {"listing_id": f"l{i}", "cloudinary_public_id": f"shop/{i}", "position": 1}
                for i in range(0, n + 1)
            ],
        }
    )


@pytest.fixture(autouse=True)
def _visibility(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rec, "active_vendor_ids", lambda _c, ids: set(ids))
    monkeypatch.setattr(rec, "fetch_demo_only_vendor_ids", lambda _c, _ids: set())
    monkeypatch.setattr(rec, "fetch_demo_listing_ids", lambda _c, _ids: set())
    monkeypatch.setattr(
        rec, "cloudinary_image_url", lambda pid: f"https://img.test/{pid}" if pid else None
    )
    monkeypatch.setenv("PUBLIC_SITE_URL", "https://vergeo5.com")


def test_up_to_six_picks_never_the_bought_item() -> None:
    picks = rec.related_picks(_world(), "o1", template="order_confirmed")
    assert len(picks) == 6
    assert all("prod-0" not in p["item_url"] for p in picks)
    assert picks[0]["item_url"].endswith(
        "utm_source=email&utm_medium=order&utm_campaign=order_confirmed"
    )
    assert picks[0]["discount_percent"] == 20


def test_fewer_than_four_valid_picks_means_no_block() -> None:
    assert rec.related_picks(_world(3), "o1", template="order_confirmed") == []


def test_out_of_stock_wholesale_unapproved_and_imageless_are_excluded() -> None:
    world = _world(6)
    world.tables["vendor_listings"][1]["stock_qty"] = 0  # out of stock
    world.tables["vendor_listings"][2]["wholesale"] = True
    world.tables["products"][3]["status"] = "pending_moderation"  # pending approval
    world.tables["listing_images"] = [
        i for i in world.tables["listing_images"] if i["listing_id"] != "l4"
    ]
    picks = rec.related_picks(world, "o1", template="order_confirmed")
    # only Thing 5 and Thing 6 stay valid: fewer than four, so nothing is shown
    assert picks == []


def test_demo_and_suspended_vendors_are_excluded(monkeypatch: pytest.MonkeyPatch) -> None:
    world = _world(7)
    monkeypatch.setattr(rec, "fetch_demo_listing_ids", lambda _c, _ids: {"l1", "l2"})
    picks = rec.related_picks(world, "o1", template="order_confirmed")
    assert {p["title"] for p in picks}.isdisjoint({"Thing 1", "Thing 2"})
    monkeypatch.setattr(rec, "active_vendor_ids", lambda _c, _ids: set())
    assert rec.related_picks(world, "o1", template="order_confirmed") == []


def test_bought_product_from_another_shop_is_excluded() -> None:
    world = _world(7)
    world.tables["vendor_listings"].append(
        _listing(99, product_id="p0", vendor_id="v2", title_override="BOUGHT ITEM elsewhere")
    )
    picks = rec.related_picks(world, "o1", template="order_confirmed")
    assert picks and all("/en/p/prod-0?" not in p["item_url"] for p in picks)


def test_each_product_appears_once_and_duplicates_do_not_reach_the_minimum() -> None:
    world = _world(3)
    world.tables["vendor_listings"].append(_listing(98, product_id="p1", vendor_id="v2"))
    # three products in four listings: still under the minimum of four
    assert rec.related_picks(world, "o1", template="order_confirmed") == []
    world = _world(5)
    world.tables["vendor_listings"].append(_listing(98, product_id="p1", vendor_id="v2"))
    urls = [p["item_url"] for p in rec.related_picks(world, "o1", template="order_confirmed")]
    assert len(urls) == len(set(urls)) == 5


def test_illustrations_are_not_offered_as_photos() -> None:
    world = _world(4)
    world.tables["listing_images"][1]["cloudinary_public_id"] = "shop/illustration/1"
    assert rec.related_picks(world, "o1", template="order_confirmed") == []


def test_links_follow_the_configured_site(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rec, "public_site_url", lambda: "https://staging.example")
    picks = rec.related_picks(_world(), "o1", template="order_confirmed")
    assert all(p["item_url"].startswith("https://staging.example/en/p/") for p in picks)


def test_failure_returns_empty() -> None:
    class _Boom:
        def table(self, _n: str) -> Any:
            raise RuntimeError("db down")

    assert rec.related_picks(_Boom(), "o1", template="order_confirmed") == []


def _picks(n: int) -> list[dict[str, Any]]:
    return [
        {
            "title": f"<b>T{i}</b>",
            "price_ngwee": 8000,
            "compare_at_ngwee": 10000,
            "discount_percent": 20,
            "image_url": "https://img.test/a.jpg",
            "item_url": f"https://vergeo5.com/en/p/t{i}",
        }
        for i in range(n)
    ]


def test_block_renders_escaped_with_real_discount() -> None:
    block = build_recommendations_html("order_confirmed", {"recommendations": _picks(4)})
    assert "You may also like" in block
    assert "&lt;b&gt;T0" in block and "<b>T0" not in block
    assert "-20%" in block and "K100.00" in block and "K80.00" in block


@pytest.mark.parametrize(
    ("template", "n"),
    [("order_confirmed", 3), ("order_shipped", 6), ("order_cancelled", 6), ("order_delivered", 0)],
)
def test_block_absent_when_too_few_or_wrong_template(template: str, n: int) -> None:
    assert build_recommendations_html(template, {"recommendations": _picks(n)}) == ""


def test_non_https_links_are_dropped() -> None:
    bad = _picks(4)
    bad[0]["item_url"] = "javascript:alert(1)"
    assert build_recommendations_html("order_confirmed", {"recommendations": bad}) == ""


def test_rendered_confirmed_email_includes_the_block(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ORDER_EMAILS_V2", "true")
    _, html_body, _, _ = render_email_html(
        "order_confirmed", payload={"order_reference": "ABCD1234", "recommendations": _picks(5)}
    )
    assert html_body.count("You may also like") == 1


@pytest.mark.parametrize("flag", [None, "false", "1"])
def test_rendered_email_has_no_block_unless_flag_is_true(
    monkeypatch: pytest.MonkeyPatch, flag: str | None
) -> None:
    if flag is None:
        monkeypatch.delenv("ORDER_EMAILS_V2", raising=False)
    else:
        monkeypatch.setenv("ORDER_EMAILS_V2", flag)
    _, html_body, _, _ = render_email_html(
        "order_confirmed", payload={"order_reference": "ABCD1234", "recommendations": _picks(5)}
    )
    assert "You may also like" not in html_body


def _confirm(
    monkeypatch: pytest.MonkeyPatch, *, flag: str, client: Any
) -> tuple[list[str], dict[str, Any]]:
    """Run the confirmed-order event; return which orders were queried and what was queued."""
    calls: list[str] = []
    emitted: list[dict[str, Any]] = []

    def _related(_client: Any, order_id: str, *, template: str) -> list[dict[str, Any]]:
        calls.append(order_id)
        return _picks(4)

    monkeypatch.setenv("ORDER_EMAILS_V2", flag)
    monkeypatch.setattr(order_events, "related_picks", _related)
    monkeypatch.setattr(order_events, "build_order_email_context", lambda _c, _o: {})
    monkeypatch.setattr(order_events, "_resolve_recipient", lambda *_a, **_k: "u1")
    monkeypatch.setattr(order_events, "emit_event", lambda _c, **kw: emitted.append(kw["payload"]))

    order_events.emit_order_lifecycle(client, event="order_confirmed", order_row={"id": "o1"})

    assert len(emitted) == 1
    return calls, emitted[0]


def _profile(prefs: Any) -> _Client:
    return _Client({"profiles": [{"id": "u1", "notif_prefs": prefs}]})


@pytest.mark.parametrize(("flag", "expected"), [("true", 1), ("", 0)])
def test_picks_are_only_queried_when_flag_is_on(
    monkeypatch: pytest.MonkeyPatch, flag: str, expected: int
) -> None:
    calls, payload = _confirm(monkeypatch, flag=flag, client=_profile({"email": True}))
    assert len(calls) == expected
    assert ("recommendations" in payload) is bool(expected)


def test_customer_who_agreed_to_marketing_email_sees_the_block(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, payload = _confirm(monkeypatch, flag="true", client=_profile({"email": True}))
    _, html_body, _, _ = render_email_html("order_confirmed", payload=payload)
    assert "You may also like" in html_body


@pytest.mark.parametrize(
    "client",
    [
        _profile({"email": False}),
        _profile({"email": "true"}),
        _profile({}),
        _profile(None),
        _Client({}),
    ],
    ids=["said-no", "not-a-boolean", "never-chose", "null", "no-profile"],
)
def test_without_consent_the_order_email_still_goes_out_without_the_block(
    monkeypatch: pytest.MonkeyPatch, client: _Client
) -> None:
    calls, payload = _confirm(monkeypatch, flag="true", client=client)
    assert calls == []
    _, html_body, _, _ = render_email_html("order_confirmed", payload=payload)
    assert "Your order is confirmed." in html_body
    assert "You may also like" not in html_body


def test_failed_consent_lookup_means_no_block(monkeypatch: pytest.MonkeyPatch) -> None:
    class _Boom:
        def table(self, _n: str) -> Any:
            raise RuntimeError("db down")

    calls, payload = _confirm(monkeypatch, flag="true", client=_Boom())
    assert calls == [] and "recommendations" not in payload
