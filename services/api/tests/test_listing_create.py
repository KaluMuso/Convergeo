from __future__ import annotations

from collections.abc import Generator
from typing import Any
from unittest.mock import MagicMock

import pytest
from app.deps import get_supabase_client
from app.main import create_app
from app.services.kyc.caps import (
    VendorCapLimits,
    VendorQuota,
    clear_vendor_cap_cache,
    get_vendor_cap_limits,
)
from app.supabase_client import get_supabase_service_client
from fastapi.testclient import TestClient

USER_ID = "11111111-1111-1111-1111-111111111111"
VENDOR_ID = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
PRODUCT_ID = "cccccccc-cccc-cccc-cccc-cccccccccccc"
CATEGORY_ID = "dddddddd-dddd-dddd-dddd-dddddddddddd"
LISTING_ID = "eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee"
OTHER_VENDOR_ID = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
LOCATION_ID = "f0000000-0000-0000-0000-000000000001"
SECONDARY_LOCATION_ID = "f0000000-0000-0000-0000-000000000002"
OTHER_VENDOR_LOCATION_ID = "f0000000-0000-0000-0000-000000000099"
VALID_TOKEN = "valid.jwt.token"
COD_CAP_NGWEE = 50_000


class FakeQuery:
    def __init__(self, parent: FakeTable, filters: list[tuple[str, str, Any]]) -> None:
        self._parent = parent
        self._filters = filters
        self._maybe_single = False
        self._pending_op: str | None = None
        self._payload: dict[str, Any] | list[dict[str, Any]] | None = None
        self._count_exact = False
        self._selected_columns = "*"
        self._orders: list[tuple[str, bool]] = []
        self._limit: int | None = None

    def select(self, columns: str, *, count: str | None = None) -> FakeQuery:
        self._selected_columns = columns
        if count == "exact":
            self._count_exact = True
        return self

    def eq(self, column: str, value: Any) -> FakeQuery:
        self._filters.append(("eq", column, value))
        return self

    def in_(self, column: str, values: list[Any]) -> FakeQuery:
        self._filters.append(("in", column, values))
        return self

    def order(self, column: str, *, desc: bool = False) -> FakeQuery:
        self._orders.append((column, desc))
        return self

    def limit(self, count: int) -> FakeQuery:
        self._limit = count
        return self

    def maybe_single(self) -> FakeQuery:
        self._maybe_single = True
        return self

    def insert(self, payload: dict[str, Any]) -> FakeQuery:
        self._pending_op = "insert"
        self._payload = payload
        return self

    def execute(self) -> MagicMock:
        if self._pending_op == "insert":
            assert isinstance(self._payload, dict)
            row = dict(self._payload)
            if "id" not in row:
                row["id"] = f"{len(self._parent.rows):08x}-fake-fake-fake-fakefakefake"
            self._parent.rows.append(row)
            return MagicMock(data=[row], count=None)

        rows = self._apply_filters(self._parent.rows)
        for column, desc in reversed(self._orders):
            rows = sorted(rows, key=lambda row: row.get(column, ""), reverse=desc)
        if self._limit is not None:
            rows = rows[: self._limit]
        if self._maybe_single:
            return MagicMock(data=rows[0] if rows else None, count=len(rows))
        count = len(rows) if self._count_exact else None
        return MagicMock(data=rows, count=count)

    def _apply_filters(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        filtered = rows
        for op, column, value in self._filters:
            if op == "eq":
                filtered = [row for row in filtered if row.get(column) == value]
            elif op == "in":
                allowed = set(value)
                filtered = [row for row in filtered if row.get(column) in allowed]
        return filtered


class FakeTable:
    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []

    def select(self, columns: str, *, count: str | None = None) -> FakeQuery:
        return FakeQuery(self, []).select(columns, count=count)

    def insert(self, payload: dict[str, Any]) -> FakeQuery:
        return FakeQuery(self, []).insert(payload)


class FakeSupabaseClient:
    def __init__(self) -> None:
        self.tables: dict[str, FakeTable] = {
            "vendors": FakeTable(),
            "vendor_listings": FakeTable(),
            "products": FakeTable(),
            "categories": FakeTable(),
            "commission_rates": FakeTable(),
            "vendor_quotas": FakeTable(),
            "platform_config": FakeTable(),
            "orders": FakeTable(),
            "kyc_records": FakeTable(),
            "vendor_locations": FakeTable(),
            "listing_location_stock": FakeTable(),
        }

    def table(self, name: str) -> FakeTable:
        return self.tables[name]


def _seed_base(fake: FakeSupabaseClient, *, kyc_tier: int = 1, listing_count: int = 0) -> None:
    fake.tables["vendors"].rows.append(
        {
            "id": VENDOR_ID,
            "owner_user_id": USER_ID,
            "status": "active",
            "kyc_tier": kyc_tier,
            "preferred_badge": False,
        }
    )
    fake.tables["kyc_records"].rows.append(
        {
            "id": f"kyc-{VENDOR_ID}",
            "vendor_id": VENDOR_ID,
            "tier": kyc_tier,
            "status": "approved",
            "doc_storage_paths": ["kyc/doc.jpg"],
            "momo_name_match": {"matched": True},
            "reviewed_by": USER_ID,
            "reviewed_at": "2026-07-01T00:00:00Z",
            "decision_reason": "seed",
        }
    )
    fake.tables["categories"].rows.append(
        {
            "id": CATEGORY_ID,
            "name": "Electronics",
            "commission_key": "electronics",
        }
    )
    fake.tables["products"].rows.append(
        {
            "id": PRODUCT_ID,
            "name": "Smartphone X1",
            "slug": "smartphone-x1",
            "brand": "Demo",
            "spec": {"storage": "128GB"},
            "category_id": CATEGORY_ID,
            "status": "active",
            "categories": {"name": "Electronics", "commission_key": "electronics"},
        }
    )
    fake.tables["commission_rates"].rows.extend(
        [
            {"category_key": "electronics", "rate_bps": 500},
            {"category_key": "default", "rate_bps": 800},
        ]
    )
    fake.tables["vendor_quotas"].rows.append(
        {
            "tier": kyc_tier,
            "max_listings": 30 if kyc_tier == 1 else 9999,
            "first_orders_cap_ngwee": COD_CAP_NGWEE if kyc_tier == 1 else None,
            "first_orders_count": 5 if kyc_tier == 1 else None,
            "payout_velocity": {"max_payouts_per_day": 1, "max_amount_ngwee_per_day": 100_000},
        }
    )
    fake.tables["platform_config"].rows.append({"key": "cod_cap_ngwee", "value": COD_CAP_NGWEE})
    fake.tables["vendor_locations"].rows.append(
        {
            "id": LOCATION_ID,
            "vendor_id": VENDOR_ID,
            "status": "active",
            "is_primary": True,
            "created_at": "2026-01-01T00:00:00Z",
        }
    )
    for index in range(listing_count):
        fake.tables["vendor_listings"].rows.append(
            {
                "id": f"listing-{index:02d}",
                "vendor_id": VENDOR_ID,
                "status": "active",
            }
        )


def _mock_auth(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.core.auth.verify_supabase_jwt",
        lambda token, settings: {"sub": USER_ID, "exp": 9_999_999_999},
    )
    monkeypatch.setattr(
        "app.core.auth._load_user_roles",
        lambda user_id, service_client: frozenset({"vendor"}),
    )


def _mock_supabase(monkeypatch: pytest.MonkeyPatch, fake: FakeSupabaseClient) -> MagicMock:
    service_wrapper = MagicMock()
    service_wrapper.client = fake
    monkeypatch.setattr("app.deps.get_supabase_service_client", lambda: service_wrapper)
    monkeypatch.setattr("app.deps.get_supabase_client", lambda: iter([service_wrapper]))
    monkeypatch.setattr("app.supabase_client.get_supabase_service_client", lambda: service_wrapper)
    monkeypatch.setattr("app.core.auth.get_supabase_service_client", lambda: service_wrapper)
    return service_wrapper


def _apply_supabase_overrides(app: Any, service_wrapper: MagicMock) -> None:
    def mock_get_supabase_client() -> MagicMock:
        return service_wrapper

    app.dependency_overrides[get_supabase_client] = mock_get_supabase_client
    app.dependency_overrides[get_supabase_service_client] = lambda: service_wrapper


@pytest.fixture
def fake_client() -> FakeSupabaseClient:
    clear_vendor_cap_cache()
    return FakeSupabaseClient()


@pytest.fixture(autouse=True)
def block_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def reject_connection(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("Listing contract tests must not open network connections")

    monkeypatch.setattr("socket.socket.connect", reject_connection)
    monkeypatch.setattr("socket.create_connection", reject_connection)


@pytest.fixture
def listing_client(
    monkeypatch: pytest.MonkeyPatch,
    fake_client: FakeSupabaseClient,
) -> Generator[TestClient, None, None]:
    _mock_auth(monkeypatch)
    service_wrapper = _mock_supabase(monkeypatch, fake_client)
    _seed_base(fake_client)
    app = create_app()
    _apply_supabase_overrides(app, service_wrapper)
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client
    app.dependency_overrides.clear()


def _auth_headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {VALID_TOKEN}"}


def _base_payload(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "mode": "attach",
        "product_id": PRODUCT_ID,
        "price_ngwee": 123_456,
        "condition": "new",
        "stock_mode": "tracked",
        "stock_qty": 5,
        "publish": True,
    }
    payload.update(overrides)
    return payload


def _standalone_payload(product_class: str, **overrides: Any) -> dict[str, Any]:
    payload = _base_payload(
        mode="quick_list",
        product_id=None,
        title_override="Handcrafted dining chair",
        product_class=product_class,
        category_id=CATEGORY_ID,
        description="  Handcrafted dining chair with a solid timber frame.  ",
        publish=False,
    )
    if product_class == "D":
        payload.update(condition="used", defect_notes="Visible scratch along the left arm")
    else:
        payload.update(
            fulfilment_mode="made_to_order",
            lead_time_days=21,
            vendor_capacity_per_week=3,
        )
    payload.update(overrides)
    return payload


def _assert_no_offer_writes(fake_client: FakeSupabaseClient) -> None:
    assert len(fake_client.tables["products"].rows) == 1
    assert fake_client.tables["vendor_listings"].rows == []


def _seed_shop_location(
    fake_client: FakeSupabaseClient,
    *,
    location_id: str = LOCATION_ID,
    vendor_id: str = VENDOR_ID,
    is_primary: bool = True,
    status: str = "active",
) -> None:
    fake_client.tables["vendor_locations"].rows.append(
        {
            "id": location_id,
            "vendor_id": vendor_id,
            "status": status,
            "is_primary": is_primary,
            "created_at": "2026-01-01T00:00:00Z",
        }
    )


def test_publish_stocked_listing_seeds_branch_stock_at_primary_location(
    listing_client: TestClient, fake_client: FakeSupabaseClient
) -> None:
    fake_client.tables["vendor_locations"].rows.clear()
    _seed_shop_location(fake_client, is_primary=False)
    _seed_shop_location(fake_client, location_id=SECONDARY_LOCATION_ID, is_primary=True)
    response = listing_client.post(
        "/vendor/listings",
        headers=_auth_headers(),
        json=_base_payload(stock_qty=5, publish=True),
    )
    assert response.status_code == 200, response.text
    branch_rows = fake_client.tables["listing_location_stock"].rows
    assert len(branch_rows) == 1
    assert branch_rows[0]["stock_qty"] == 5
    assert branch_rows[0]["location_id"] == SECONDARY_LOCATION_ID
    assert branch_rows[0]["listing_id"] == response.json()["listing_id"]


def test_publish_stocked_listing_without_shop_location_blocked(
    listing_client: TestClient, fake_client: FakeSupabaseClient
) -> None:
    fake_client.tables["vendor_locations"].rows.clear()
    response = listing_client.post(
        "/vendor/listings",
        headers=_auth_headers(),
        json=_base_payload(stock_qty=5, publish=True),
    )
    assert response.status_code == 422
    body = response.json()
    assert body["error"]["code"] == "listing_publish_blocked"
    fields = body["error"]["details"]["fields"]
    assert any(f["field"] == "shop_location" for f in fields)
    assert fake_client.tables["vendor_listings"].rows == []
    assert fake_client.tables["listing_location_stock"].rows == []


def test_zero_stock_publish_uses_primary_branch_not_rival_vendor(
    listing_client: TestClient, fake_client: FakeSupabaseClient
) -> None:
    _seed_shop_location(fake_client)
    fake_client.tables["vendor_locations"].rows.append(
        {
            "id": OTHER_VENDOR_LOCATION_ID,
            "vendor_id": OTHER_VENDOR_ID,
            "status": "active",
            "is_primary": True,
            "created_at": "2026-01-02T00:00:00Z",
        }
    )
    response = listing_client.post(
        "/vendor/listings",
        headers=_auth_headers(),
        json=_base_payload(stock_qty=0, publish=True),
    )
    assert response.status_code == 200, response.text
    branch_rows = fake_client.tables["listing_location_stock"].rows
    assert len(branch_rows) == 1
    assert branch_rows[0]["location_id"] == LOCATION_ID
    assert branch_rows[0]["stock_qty"] == 0


def test_attach_creation_path(listing_client: TestClient) -> None:
    response = listing_client.post(
        "/vendor/listings",
        headers=_auth_headers(),
        json=_base_payload(),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["mode"] == "attach"
    assert body["status"] == "active"
    assert body["product_id"] == PRODUCT_ID
    assert body["commission"]["rate_bps"] == 500
    assert body["commission"]["rate_percent"] == 5.0


@pytest.mark.parametrize("condition", ["new", "refurbished"])
@pytest.mark.parametrize("mode", ["attach", "new_canonical"])
def test_condition_detail_mirrors_explicit_validated_condition(
    listing_client: TestClient, fake_client: FakeSupabaseClient,
    condition: str, mode: str,
) -> None:
    payload = _base_payload(condition=condition, publish=False)
    if mode == "new_canonical":
        payload.update(mode=mode, product_id=None, product_name="New Gadget Pro",
                       category_id=CATEGORY_ID)
    response = listing_client.post("/vendor/listings", headers=_auth_headers(), json=payload)
    assert response.status_code == 200, response.text
    created = fake_client.tables["vendor_listings"].rows[-1]
    assert created["condition"] == condition
    assert created["condition_detail"] == condition
    assert created["status"] == "draft"


@pytest.mark.parametrize("condition", [None, "", "open_box", "used_good", "invalid", True])
def test_condition_detail_is_not_invented_for_invalid_condition(
    listing_client: TestClient, fake_client: FakeSupabaseClient, condition: Any,
) -> None:
    payload = _base_payload(condition=condition)
    response = listing_client.post("/vendor/listings", headers=_auth_headers(), json=payload)
    assert response.status_code == 422
    _assert_no_offer_writes(fake_client)


def test_missing_explicit_condition_is_rejected_instead_of_defaulting_new(
    listing_client: TestClient, fake_client: FakeSupabaseClient,
) -> None:
    payload = _base_payload()
    del payload["condition"]
    response = listing_client.post("/vendor/listings", headers=_auth_headers(), json=payload)
    assert response.status_code == 422
    _assert_no_offer_writes(fake_client)


def test_caller_cannot_override_validated_condition_mirror(
    listing_client: TestClient, fake_client: FakeSupabaseClient,
) -> None:
    response = listing_client.post(
        "/vendor/listings", headers=_auth_headers(),
        json=_base_payload(condition="new", condition_detail="refurbished"),
    )
    assert response.status_code == 422
    _assert_no_offer_writes(fake_client)


def test_new_canonical_creation_path(
    listing_client: TestClient,
    fake_client: FakeSupabaseClient,
) -> None:
    fake_client.tables["categories"].rows[0]["parent_id"] = "parent-category"
    response = listing_client.post(
        "/vendor/listings",
        headers=_auth_headers(),
        json=_base_payload(
            mode="new_canonical",
            product_id=None,
            product_name="New Gadget Pro",
            category_id=CATEGORY_ID,
            brand="Acme",
            spec={"color": "black"},
        ),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["mode"] == "new_canonical"
    assert body["status"] == "draft"
    assert body["product_status"] == "pending_moderation"
    assert len(fake_client.tables["products"].rows) == 2
    created_product = fake_client.tables["products"].rows[-1]
    assert created_product["status"] == "pending_moderation"
    assert created_product["category_id"] == CATEGORY_ID


@pytest.mark.parametrize("product_class", ["A", "B", "C"])
@pytest.mark.parametrize("publish", [False, True])
def test_quick_list_canonical_classes_rejected_before_write(
    listing_client: TestClient,
    fake_client: FakeSupabaseClient,
    product_class: str,
    publish: bool,
) -> None:
    response = listing_client.post(
        "/vendor/listings",
        headers=_auth_headers(),
        json=_base_payload(
            mode="quick_list",
            product_id=None,
            title_override="Fresh tomatoes per kg",
            product_class=product_class,
            publish=publish,
        ),
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "canonical_product_required"
    _assert_no_offer_writes(fake_client)


def test_per_measure_fields_are_persisted(
    listing_client: TestClient,
    fake_client: FakeSupabaseClient,
) -> None:
    response = listing_client.post(
        "/vendor/listings",
        headers=_auth_headers(),
        json=_base_payload(
            title_override="Fabric sold by half metre",
            sale_unit="metre",
            unit_step_milli=500,
            min_steps=2,
        ),
    )

    assert response.status_code == 200
    created = fake_client.tables["vendor_listings"].rows[-1]
    assert created["sale_unit"] == "metre"
    assert created["unit_step_milli"] == 500
    assert created["min_steps"] == 2


def test_class_d_draft_persists_used_disclosure(
    listing_client: TestClient,
    fake_client: FakeSupabaseClient,
) -> None:
    response = listing_client.post(
        "/vendor/listings",
        headers=_auth_headers(),
        json=_base_payload(
            mode="quick_list",
            product_id=None,
            title_override="Pre-owned carved chair",
            product_class="D",
            condition="used",
            defect_notes="Visible scratch along the left arm",
            category_id=CATEGORY_ID,
            description="Pre-owned carved chair with a solid timber frame.",
            publish=False,
        ),
    )

    assert response.status_code == 200
    assert response.json()["status"] == "draft"
    assert response.json()["requires_evidence"] is True
    created = fake_client.tables["vendor_listings"].rows[-1]
    assert created["product_id"] is None
    assert created["product_class"] == "D"
    assert created["category_id"] == CATEGORY_ID
    assert len(created["description"]) >= 20
    assert created["condition"] == "used"
    assert created["defect_notes"] == "Visible scratch along the left arm"
    assert created["category_id"] == CATEGORY_ID
    assert created["description"] == "Pre-owned carved chair with a solid timber frame."
    assert len(fake_client.tables["products"].rows) == 1


def test_class_d_new_tshirt_draft_is_allowed_and_mirrors_condition(
    listing_client: TestClient,
    fake_client: FakeSupabaseClient,
) -> None:
    response = listing_client.post(
        "/vendor/listings",
        headers=_auth_headers(),
        json=_base_payload(
            mode="quick_list",
            product_id=None,
            title_override="Hand-printed T-shirt",
            product_class="D",
            condition="new",
            category_id=CATEGORY_ID,
            description="Hand-printed cotton T-shirt, one of a kind design.",
            fulfilment_options=["lusaka_delivery", "pickup_shop", "pickup_nationwide"],
            publish=False,
        ),
    )

    assert response.status_code == 200, response.text
    created = fake_client.tables["vendor_listings"].rows[-1]
    assert created["condition"] == "new"
    assert created["condition_detail"] == "new"
    assert created["fulfilment_options"] == [
        "lusaka_delivery",
        "pickup_shop",
        "pickup_nationwide",
    ]


def test_used_draft_sends_a_used_grade_the_database_accepts(
    listing_client: TestClient,
    fake_client: FakeSupabaseClient,
) -> None:
    response = listing_client.post(
        "/vendor/listings",
        headers=_auth_headers(),
        json=_base_payload(
            mode="quick_list",
            product_id=None,
            title_override="Pre-owned carved chair",
            product_class="D",
            condition="used",
            condition_detail="used_fair",
            defect_notes="Visible scratch along the left arm",
            category_id=CATEGORY_ID,
            description="Pre-owned carved chair with a solid timber frame.",
            publish=False,
        ),
    )
    assert response.status_code == 200, response.text
    assert fake_client.tables["vendor_listings"].rows[-1]["condition_detail"] == "used_fair"

    default = listing_client.post(
        "/vendor/listings",
        headers=_auth_headers(),
        json=_base_payload(
            mode="quick_list",
            product_id=None,
            title_override="Pre-owned carved stool",
            product_class="D",
            condition="used",
            defect_notes="Visible scratch along the left arm",
            category_id=CATEGORY_ID,
            description="Pre-owned carved stool with a solid timber frame.",
            publish=False,
        ),
    )
    assert default.status_code == 200, default.text
    assert fake_client.tables["vendor_listings"].rows[-1]["condition_detail"] == "used_good"


def test_validation_errors_name_the_field(listing_client: TestClient) -> None:
    response = listing_client.post(
        "/vendor/listings",
        headers=_auth_headers(),
        json=_base_payload(
            mode="quick_list",
            product_id=None,
            title_override="Pre-owned carved chair",
            product_class="D",
            condition="used",
            defect_notes="scratch",
            category_id=CATEGORY_ID,
            description="Pre-owned carved chair with a solid timber frame.",
            publish=False,
        ),
    )
    assert response.status_code == 422
    fields = response.json()["error"]["details"]["fields"]
    assert fields[0]["field"] == "defect_notes"
    assert fields[0]["code"] == "defect_notes_required"


def test_standalone_details_missing_returns_per_field_errors(
    listing_client: TestClient,
) -> None:
    response = listing_client.post(
        "/vendor/listings",
        headers=_auth_headers(),
        json=_base_payload(
            mode="quick_list",
            product_id=None,
            title_override="Pre-owned carved chair",
            product_class="D",
            condition="new",
            category_id=None,
            description="short",
            publish=False,
        ),
    )
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "standalone_details_required"
    assert {item["field"] for item in error["details"]["fields"]} == {
        "category_id",
        "description",
    }
    assert error["details"]["intent"] == "draft"


def test_class_d_cannot_publish_before_evidence_upload(listing_client: TestClient) -> None:
    response = listing_client.post(
        "/vendor/listings",
        headers=_auth_headers(),
        json=_base_payload(
            mode="quick_list",
            product_id=None,
            title_override="Pre-owned carved chair",
            product_class="D",
            condition="used",
            defect_notes="Visible scratch along the left arm",
            category_id=CATEGORY_ID,
            description="Pre-owned carved chair with a solid timber frame.",
            publish=True,
        ),
    )

    assert response.status_code == 422


@pytest.mark.parametrize("product_class", ["D", "E"])
@pytest.mark.parametrize("mode", ["attach", "new_canonical", "quick_list"])
def test_class_d_and_e_reject_canonical_attachment(
    listing_client: TestClient,
    fake_client: FakeSupabaseClient,
    product_class: str,
    mode: str,
) -> None:
    strategy_fields: dict[str, Any]
    if product_class == "D":
        strategy_fields = {
            "condition": "used",
            "defect_notes": "Visible scratch along the left arm",
        }
    else:
        strategy_fields = {
            "fulfilment_mode": "made_to_order",
            "lead_time_days": 14,
            "vendor_capacity_per_week": 5,
        }
    response = listing_client.post(
        "/vendor/listings",
        headers=_auth_headers(),
        json=_base_payload(
            mode=mode,
            product_class=product_class,
            product_name="Handcrafted dining chair",
            title_override="Handcrafted dining chair",
            category_id=CATEGORY_ID,
            publish=False,
            **strategy_fields,
        ),
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "standalone_product_class_required"
    _assert_no_offer_writes(fake_client)


def test_class_e_quick_list_persists_made_to_order_fields(
    listing_client: TestClient,
    fake_client: FakeSupabaseClient,
) -> None:
    response = listing_client.post(
        "/vendor/listings",
        headers=_auth_headers(),
        json=_base_payload(
            mode="quick_list",
            product_id=None,
            title_override="Custom dining table",
            product_class="E",
            fulfilment_mode="made_to_order",
            lead_time_days=21,
            vendor_capacity_per_week=3,
            category_id=CATEGORY_ID,
            description="Custom dining table built from solid timber.",
            publish=False,
        ),
    )

    assert response.status_code == 200
    created = fake_client.tables["vendor_listings"].rows[-1]
    assert created["product_id"] is None
    assert created["product_class"] == "E"
    assert created["status"] == "draft"
    assert created["category_id"] == CATEGORY_ID
    assert len(created["description"]) >= 20
    assert created["fulfilment_mode"] == "made_to_order"
    assert created["lead_time_days"] == 21
    assert created["vendor_capacity_per_week"] == 3
    assert created["status"] == "draft"
    assert created["category_id"] == CATEGORY_ID
    assert created["description"] == "Custom dining table built from solid timber."
    assert len(fake_client.tables["products"].rows) == 1


@pytest.mark.parametrize("product_class", ["D", "E"])
def test_standalone_draft_persists_trimmed_own_content(
    listing_client: TestClient,
    fake_client: FakeSupabaseClient,
    product_class: str,
) -> None:
    response = listing_client.post(
        "/vendor/listings",
        headers=_auth_headers(),
        json=_standalone_payload(product_class, description="  12345678901234567890  "),
    )

    assert response.status_code == 200
    assert response.json()["status"] == "draft"
    assert response.json()["product_id"] is None
    assert response.json()["requires_evidence"] is (product_class == "D")
    created = fake_client.tables["vendor_listings"].rows[-1]
    assert created["category_id"] == CATEGORY_ID
    assert created["description"] == "12345678901234567890"
    assert created["price_ngwee"] == 123_456
    assert len(fake_client.tables["products"].rows) == 1


@pytest.mark.parametrize("product_class", ["D", "E"])
@pytest.mark.parametrize("category_id", [None, "", "   "])
def test_standalone_category_required_before_write(
    listing_client: TestClient,
    fake_client: FakeSupabaseClient,
    product_class: str,
    category_id: str | None,
) -> None:
    payload = _standalone_payload(product_class, category_id=category_id)
    response = listing_client.post("/vendor/listings", headers=_auth_headers(), json=payload)

    assert response.status_code == 422
    assert "category_id" in response.text
    _assert_no_offer_writes(fake_client)


@pytest.mark.parametrize("product_class", ["D", "E"])
@pytest.mark.parametrize(
    "description", [None, "", "   ", "1234567890123456789", " 1234567890123456789 "]
)
def test_standalone_description_required_before_write(
    listing_client: TestClient,
    fake_client: FakeSupabaseClient,
    product_class: str,
    description: str | None,
) -> None:
    payload = _standalone_payload(
        product_class,
        description=description,
        brand="A long brand is not a listing-owned description",
    )
    if description is None:
        payload.pop("description")
    response = listing_client.post("/vendor/listings", headers=_auth_headers(), json=payload)

    assert response.status_code == 422
    _assert_no_offer_writes(fake_client)


@pytest.mark.parametrize("product_class", ["D", "E"])
@pytest.mark.parametrize("category_case", ["missing", "db_prohibited", "screen_prohibited"])
def test_standalone_category_is_moderated_before_write(
    listing_client: TestClient,
    fake_client: FakeSupabaseClient,
    product_class: str,
    category_case: str,
) -> None:
    if category_case != "missing":
        fake_client.tables["categories"].rows.append(
            {
                "id": PROHIBITED_CATEGORY_ID,
                "name": "Alcohol",
                "commission_key": "alcohol",
                "prohibited": category_case == "db_prohibited",
            }
        )
    response = listing_client.post(
        "/vendor/listings",
        headers=_auth_headers(),
        json=_standalone_payload(product_class, category_id=PROHIBITED_CATEGORY_ID),
    )

    assert response.status_code == (404 if category_case == "missing" else 422)
    error = response.json()["error"]
    assert error["code"] == ("not_found" if category_case == "missing" else "prohibited_listing")
    if category_case != "missing":
        assert error["details"]["reason"] == "category"
    _assert_no_offer_writes(fake_client)


@pytest.mark.parametrize("product_class", ["D", "E"])
@pytest.mark.parametrize("field", ["title_override", "description", "brand"])
def test_standalone_supplied_content_is_screened_before_write(
    listing_client: TestClient,
    fake_client: FakeSupabaseClient,
    product_class: str,
    field: str,
) -> None:
    payload = _standalone_payload(product_class)
    payload[field] = "Solid timber chair bundled with a bottle of whisky"
    response = listing_client.post("/vendor/listings", headers=_auth_headers(), json=payload)

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "prohibited_listing"
    assert error["details"]["reason"] == "keyword"
    _assert_no_offer_writes(fake_client)


@pytest.mark.parametrize(
    "overrides",
    [
        {"lead_time_days": None},
        {"vendor_capacity_per_week": None},
        {"vendor_capacity_per_week": 2, "min_steps": 3},
        {"fulfilment_mode": "stocked", "lead_time_days": None},
    ],
)
def test_standalone_e_preserves_fulfilment_validation(
    listing_client: TestClient,
    fake_client: FakeSupabaseClient,
    overrides: dict[str, Any],
) -> None:
    response = listing_client.post(
        "/vendor/listings",
        headers=_auth_headers(),
        json=_standalone_payload("E", **overrides),
    )

    assert response.status_code == 422
    _assert_no_offer_writes(fake_client)


def test_t1_wholesale_denied(listing_client: TestClient) -> None:
    response = listing_client.post(
        "/vendor/listings",
        headers=_auth_headers(),
        json=_base_payload(
            wholesale=True,
            price_tiers=[{"min_qty": 10, "price_ngwee": 100_000}],
            moq=10,
        ),
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "wholesale_requires_t2"
    assert (
        response.json()["error"]["details"]["message_key"]
        == "vendor.listings.errors.wholesale_requires_t2"
    )


def test_price_conversion_exactness_rejects_float() -> None:
    from app.routers.vendor_listings import ListingCreateRequest
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        ListingCreateRequest.model_validate(
            {
                **_base_payload(),
                "price_ngwee": 123_456.56,
            }
        )


def test_price_exact_ngwee_k1234_56(listing_client: TestClient) -> None:
    response = listing_client.post(
        "/vendor/listings",
        headers=_auth_headers(),
        json=_base_payload(price_ngwee=123_456),
    )
    assert response.status_code == 200
    assert response.json()["listing_id"]


def test_cap_integration_31st_t1_listing_returns_403(
    monkeypatch: pytest.MonkeyPatch,
    fake_client: FakeSupabaseClient,
) -> None:
    _mock_auth(monkeypatch)
    service_wrapper = _mock_supabase(monkeypatch, fake_client)
    _seed_base(fake_client, listing_count=30)

    async def at_cap_limits() -> VendorCapLimits:
        quota = VendorQuota(
            tier=1,
            max_listings=30,
            first_orders_cap_ngwee=COD_CAP_NGWEE,
            first_orders_count=5,
            payout_velocity={"max_payouts_per_day": 1, "max_amount_ngwee_per_day": 100_000},
        )
        return VendorCapLimits(
            vendor_id=VENDOR_ID,
            kyc_tier=1,
            quota=quota,
            cod_cap_ngwee=COD_CAP_NGWEE,
            listing_count=30,
            order_count=0,
        )

    app = create_app()
    _apply_supabase_overrides(app, service_wrapper)
    app.dependency_overrides[get_vendor_cap_limits] = at_cap_limits
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.post(
            "/vendor/listings",
            headers=_auth_headers(),
            json=_base_payload(),
        )
    app.dependency_overrides.clear()
    assert response.status_code == 403
    assert response.json()["error"]["details"]["message_key"] == "vendor.caps.listing_limit"


def test_canonical_preview_returns_commission(listing_client: TestClient) -> None:
    response = listing_client.get(
        f"/vendor/listings/canonical/{PRODUCT_ID}",
        headers=_auth_headers(),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["name"] == "Smartphone X1"
    assert body["commission"]["rate_bps"] == 500
    assert body["commission"]["rate_percent"] == 5.0


PROHIBITED_CATEGORY_ID = "ffffffff-ffff-ffff-ffff-ffffffffffff"


def test_prohibited_category_rejected(
    listing_client: TestClient,
    fake_client: FakeSupabaseClient,
) -> None:
    fake_client.tables["categories"].rows.append(
        {
            "id": PROHIBITED_CATEGORY_ID,
            "name": "Alcohol",
            "commission_key": "alcohol",
            "prohibited": True,
        }
    )
    response = listing_client.post(
        "/vendor/listings",
        headers=_auth_headers(),
        json=_base_payload(
            mode="new_canonical",
            product_id=None,
            product_name="Case of soft drinks",
            category_id=PROHIBITED_CATEGORY_ID,
        ),
    )
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "prohibited_listing"
    assert error["details"]["message_key"] == "vendor.listings.errors.submitFailed"
    assert error["details"]["reason"] == "category"
    # No canonical product should have been created for a rejected category.
    assert len(fake_client.tables["products"].rows) == 1


def test_benign_category_new_canonical_passes(
    listing_client: TestClient,
    fake_client: FakeSupabaseClient,
) -> None:
    response = listing_client.post(
        "/vendor/listings",
        headers=_auth_headers(),
        json=_base_payload(
            mode="new_canonical",
            product_id=None,
            product_name="New Gadget Pro",
            category_id=CATEGORY_ID,
        ),
    )
    assert response.status_code == 200
    assert response.json()["mode"] == "new_canonical"
    assert len(fake_client.tables["products"].rows) == 2


def test_keyword_screen_still_fires_on_title(listing_client: TestClient) -> None:
    response = listing_client.post(
        "/vendor/listings",
        headers=_auth_headers(),
        json=_base_payload(
            mode="new_canonical",
            product_id=None,
            product_name="Bottle of whisky",
            category_id=CATEGORY_ID,
        ),
    )
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "prohibited_listing"
    assert error["details"]["reason"] == "keyword"
    assert error["details"]["message_key"] == "vendor.listings.errors.submitFailed"


def test_t2_wholesale_allowed(
    monkeypatch: pytest.MonkeyPatch,
    fake_client: FakeSupabaseClient,
) -> None:
    clear_vendor_cap_cache()
    _mock_auth(monkeypatch)
    service_wrapper = _mock_supabase(monkeypatch, fake_client)
    _seed_base(fake_client, kyc_tier=2)
    app = create_app()
    _apply_supabase_overrides(app, service_wrapper)
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.post(
            "/vendor/listings",
            headers=_auth_headers(),
            json=_base_payload(
                wholesale=True,
                price_tiers=[
                    {"min_qty": 10, "price_ngwee": 110_000},
                    {"min_qty": 50, "price_ngwee": 100_000},
                ],
                moq=10,
            ),
        )
    app.dependency_overrides.clear()
    assert response.status_code == 200
    assert response.json()["status"] == "active"


def test_canonical_details_persist_without_bypassing_moderation(
    listing_client: TestClient, fake_client: FakeSupabaseClient
) -> None:
    details = {
        "dimensions": {"value": "20 × 10", "unit": "cm"},
        "materials": ["cotton"],
        "care": "Follow supplied label",
        "weight": 0,
    }
    response = listing_client.post(
        "/vendor/listings",
        headers=_auth_headers(),
        json=_base_payload(
            mode="new_canonical",
            product_id=None,
            product_name="Detailed product",
            category_id=CATEGORY_ID,
            description="  Manufacturer-provided details.\nCare instructions.  ",
            spec=details,
        ),
    )
    assert response.status_code == 200
    saved = fake_client.tables["products"].rows[-1]
    assert saved["description"] == "Manufacturer-provided details.\nCare instructions."
    assert saved["spec"] == details
    assert saved["status"] == "pending_moderation"
    assert response.json()["status"] == "draft"
    assert response.json()["product_status"] == "pending_moderation"
    # Public API must not disclose the draft. Approval is simulated only to
    # verify the existing public read contract against these persisted fields.
    assert listing_client.get(f"/products/{saved['slug']}").status_code == 404
    saved["status"] = "active"
    public = listing_client.get(f"/products/{saved['slug']}")
    assert public.status_code == 200
    assert public.json()["description"] == saved["description"]
    assert public.json()["spec"] == details


@pytest.mark.parametrize(
    "change",
    [
        {"spec": {" ": "value"}},
        {"spec": {"x" * 81: "value"}},
        {"spec": {str(i): "value" for i in range(33)}},
        {"spec": {"care": "x" * 32001}},
        {"description": "x" * 5001},
    ],
)
def test_invalid_canonical_details_do_not_write(
    listing_client: TestClient, fake_client: FakeSupabaseClient, change: dict[str, Any]
) -> None:
    before = len(fake_client.tables["products"].rows)
    response = listing_client.post(
        "/vendor/listings",
        headers=_auth_headers(),
        json=_base_payload(
            mode="new_canonical",
            product_id=None,
            product_name="Invalid details",
            category_id=CATEGORY_ID,
            **change,
        ),
    )
    assert response.status_code == 422
    assert len(fake_client.tables["products"].rows) == before


def test_attach_details_cannot_rewrite_canonical_product(
    listing_client: TestClient, fake_client: FakeSupabaseClient
) -> None:
    import copy

    before = copy.deepcopy(fake_client.tables["products"].rows)
    response = listing_client.post(
        "/vendor/listings",
        headers=_auth_headers(),
        json=_base_payload(
            mode="attach",
            product_id=PRODUCT_ID,
            description="Unauthorized canonical replacement",
            spec={"materials": "invented"},
        ),
    )
    assert response.status_code == 200
    assert fake_client.tables["products"].rows == before


def test_canonical_spec_compact_utf8_budget_matches_browser() -> None:
    import json

    from app.routers.vendor_listings import ListingCreateRequest

    spec = {str(i): "x" * 1990 for i in range(16)}
    payload = _base_payload(
        mode="new_canonical",
        product_id=None,
        product_name="Boundary",
        category_id=CATEGORY_ID,
        spec=spec,
    )
    encoded = json.dumps(spec, ensure_ascii=False, separators=(",", ":"))
    # Fill precisely to the protocol byte limit; formatting whitespace is irrelevant.
    spec["0"] += "x" * (32000 - len(encoded.encode("utf-8")))
    assert ListingCreateRequest.model_validate(payload).spec == spec
    spec["0"] += "x"
    with pytest.raises(ValueError, match="32000-byte"):
        ListingCreateRequest.model_validate(payload)


def test_listing_category_options_preserve_parent_id(
    listing_client: TestClient, fake_client: FakeSupabaseClient
) -> None:
    fake_client.tables["categories"].rows[0].update(parent_id="parent-category", prohibited=False)
    response = listing_client.get("/vendor/listings/categories", headers=_auth_headers())
    assert response.status_code == 200
    assert response.json()[0]["id"] == CATEGORY_ID
    assert response.json()[0]["parent_id"] == "parent-category"
