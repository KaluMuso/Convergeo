"""Branch evidence path validator — shared vendor register + admin sign."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from app.errors import AppError
from app.routers.admin_branches import _signed_branch_evidence_download
from app.services.branches.evidence_paths import assert_branch_evidence_storage_path

BIZ = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
BRANCH = "aaaaaaaa-0000-0000-0000-0000000000a2"


def test_valid_branch_evidence_path_accepted() -> None:
    assert_branch_evidence_storage_path(
        business_id=BIZ,
        branch_id=BRANCH,
        kind="storefront_photo",
        storage_path=f"branches/{BIZ}/{BRANCH}/storefront_photo-1700000000.jpg",
    )


def test_kind_segment_must_match_recorded_kind() -> None:
    with pytest.raises(AppError) as exc:
        assert_branch_evidence_storage_path(
            business_id=BIZ,
            branch_id=BRANCH,
            kind="storefront_photo",
            storage_path=f"branches/{BIZ}/{BRANCH}/premises_proof-1.jpg",
        )
    assert exc.value.http_status == 422


def test_admin_sign_skips_invalid_stored_reference() -> None:
    client = MagicMock()
    client.storage.from_.return_value.create_signed_url.return_value = {
        "signedURL": "https://example.test/signed"
    }
    url = _signed_branch_evidence_download(
        client,
        business_id=BIZ,
        branch_id=BRANCH,
        kind="storefront_photo",
        path=f"branches/{BIZ}/{BRANCH}/premises_proof-1.jpg",
    )
    assert url is None
    client.storage.from_.assert_not_called()