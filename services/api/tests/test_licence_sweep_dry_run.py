"""Dry run is the default for the expired-licence sweep (no live DB)."""

from __future__ import annotations

from datetime import date
from unittest.mock import patch

from app.main import app
from app.services.vendors.license_enforcement import (
    ExpiredLicencePreview,
    ExpiredLicenceTarget,
    preview_expired_licence_targets,
)
from app.tasks.sweepers import sweep_expired_licenses
from fastapi.testclient import TestClient

_TARGET = ExpiredLicenceTarget(
    vendor_id="vendor-a",
    licence_id="licence-1",
    regulated_class="pharmacy",
    expiry_date="2026-08-05",
    license_body="HPCZ",
)
_PREVIEW = ExpiredLicencePreview(
    vendor_id="vendor-a",
    shop_name="Test Pharmacy",
    regulated_class="pharmacy",
    expiry_date="2026-08-05",
    listings_to_remove=3,
)
_HEADERS = {"X-Internal-Token": "dev-internal-sweepers"}


def test_preview_reads_only_and_dedupes_vendors() -> None:
    second = ExpiredLicenceTarget(
        vendor_id="vendor-a",
        licence_id="licence-2",
        regulated_class="clinic",
        expiry_date="2026-08-04",
        license_body=None,
    )
    with patch("app.services.vendors.license_enforcement.run_sql_script") as run_mock:
        run_mock.return_value.ok = True
        run_mock.return_value.error = None
        run_mock.return_value.rows = ["vendor-a|3|Test Pharmacy"]
        previews = preview_expired_licence_targets([_TARGET, second])

    assert len(previews) == 1
    assert previews[0].shop_name == "Test Pharmacy"
    assert previews[0].listings_to_remove == 3
    assert previews[0].regulated_class == "pharmacy"
    script = run_mock.call_args.args[0].upper()
    for word in ("UPDATE", "INSERT", "DELETE", "BEGIN"):
        assert word not in script


def test_preview_with_no_targets_runs_no_query() -> None:
    with patch("app.services.vendors.license_enforcement.run_sql_script") as run_mock:
        assert preview_expired_licence_targets([]) == []
    run_mock.assert_not_called()


def test_sweep_defaults_to_dry_run_and_changes_nothing() -> None:
    with (
        patch("app.tasks.sweepers.list_expired_licence_targets", return_value=[_TARGET]),
        patch("app.tasks.sweepers.preview_expired_licence_targets", return_value=[_PREVIEW]),
        patch("app.tasks.sweepers.enforce_expired_licence") as enforce_mock,
    ):
        result = sweep_expired_licenses(object(), today=date(2026, 8, 6))  # type: ignore[arg-type]

    enforce_mock.assert_not_called()
    assert result.dry_run is True
    assert result.scanned == 1
    assert result.vendors_suspended == 0
    assert result.listings_removed == 0
    assert result.audit_rows == 0
    assert result.would_suspend == (_PREVIEW,)


def test_endpoint_defaults_to_dry_run() -> None:
    with (
        patch("app.tasks.sweepers.list_expired_licence_targets", return_value=[_TARGET]),
        patch("app.tasks.sweepers.preview_expired_licence_targets", return_value=[_PREVIEW]),
        patch("app.tasks.sweepers.enforce_expired_licence") as enforce_mock,
    ):
        response = TestClient(app).post("/internal/sweepers/expired-licences", headers=_HEADERS)

    assert response.status_code == 200
    body = response.json()
    enforce_mock.assert_not_called()
    assert body["dry_run"] is True
    assert body["vendors_suspended"] == 0
    assert body["messages_sent"] == 0
    assert body["would_suspend"] == [
        {
            "vendor_id": "vendor-a",
            "shop_name": "Test Pharmacy",
            "regulated_class": "pharmacy",
            "expiry_date": "2026-08-05",
            "listings_to_remove": 3,
        }
    ]


def test_endpoint_real_run_needs_dry_run_false() -> None:
    from app.services.vendors.license_enforcement import LicenseEnforcementResult

    done = LicenseEnforcementResult(
        vendor_id="vendor-a",
        licence_id="licence-1",
        vendor_suspended=True,
        listings_removed=3,
        audited=True,
    )
    with (
        patch("app.tasks.sweepers.list_expired_licence_targets", return_value=[_TARGET]),
        patch("app.tasks.sweepers.enforce_expired_licence", return_value=done) as enforce_mock,
    ):
        response = TestClient(app).post(
            "/internal/sweepers/expired-licences?dry_run=false", headers=_HEADERS
        )

    assert response.status_code == 200
    body = response.json()
    enforce_mock.assert_called_once()
    assert body["dry_run"] is False
    assert body["vendors_suspended"] == 1
    assert body["listings_removed"] == 3
    assert body["would_suspend"] == []


def test_endpoint_rejects_missing_token() -> None:
    response = TestClient(app).post("/internal/sweepers/expired-licences")
    assert response.status_code in (401, 403)


def test_preview_survives_a_pipe_in_the_shop_name() -> None:
    with patch("app.services.vendors.license_enforcement.run_sql_script") as run_mock:
        run_mock.return_value.ok = True
        run_mock.return_value.error = None
        run_mock.return_value.rows = ["vendor-a|3|A | B|5|C Pharmacy"]
        previews = preview_expired_licence_targets([_TARGET])

    assert len(previews) == 1
    assert previews[0].shop_name == "A | B|5|C Pharmacy"
    assert previews[0].listings_to_remove == 3
