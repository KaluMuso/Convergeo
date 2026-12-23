"""Canonical branch evidence object-key validation (vendor register + admin sign)."""

from __future__ import annotations

import re

from app.errors import AppError

_PATH_CHARS = re.compile(r"^[A-Za-z0-9._/-]+$")
_FILENAME_TAIL = re.compile(r"^[0-9]+\.[a-z0-9]+$")


def assert_branch_evidence_storage_path(
    *,
    business_id: str,
    branch_id: str,
    kind: str,
    storage_path: str,
) -> None:
    """Reject paths outside the branch evidence namespace or signer filename shape."""
    if len(storage_path) > 300 or not _PATH_CHARS.fullmatch(storage_path):
        raise AppError(
            code="validation_error",
            message="evidence path is not in this branch folder",
            http_status=422,
            details={"message_key": "vendor.branches.errors.evidencePath"},
        )
    prefix = f"branches/{business_id}/{branch_id}/{kind}-"
    if not storage_path.startswith(prefix):
        raise AppError(
            code="validation_error",
            message="evidence path is not in this branch folder",
            http_status=422,
            details={"message_key": "vendor.branches.errors.evidencePath"},
        )
    tail = storage_path[len(prefix) :]
    if not _FILENAME_TAIL.fullmatch(tail):
        raise AppError(
            code="validation_error",
            message="evidence path does not match the branch signer format",
            http_status=422,
            details={"message_key": "vendor.branches.errors.evidencePath"},
        )
