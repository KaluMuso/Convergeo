"""One rule for private shop documents, such as the supplier photo.

- The server names every file: ``{folder}/{vendor_id}/{name}-{32 hex}``. A shop never chooses.
- A path a shop sends back is accepted only if it has exactly that shape in its own folder,
  and the file is really stored.
- The same check runs again before staff open a file, so a bad stored value is never signed.
- Staff get a link that stops working after a few minutes. The route decides who may ask for
  one and records each view first.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

from app.errors import AppError
from storage3.exceptions import StorageApiError

MAX_DOCUMENT_BYTES = 10_485_760  # the bucket's own limit (supabase/config.toml)
DOCUMENT_LINK_TTL_SECONDS = 300


class ServiceRoleClient(Protocol):
    @property
    def client(self) -> Any: ...


@dataclass(frozen=True, slots=True)
class PrivateDocumentKind:
    bucket: str
    folder: str
    name: str


@dataclass(frozen=True, slots=True)
class SignedUpload:
    bucket: str
    path: str
    token: str
    signed_url: str


@dataclass(frozen=True, slots=True)
class DocumentLink:
    signed_url: str
    expires_at: datetime


def _storage_unavailable() -> AppError:
    return AppError(
        code="document_storage_unavailable",
        message="Document storage is not available right now",
        http_status=503,
    )


def _from_storage(call: Callable[[], Any]) -> Any:
    """Run one storage call. A failure never repeats the path or the storage error text."""
    try:
        return call()
    except StorageApiError as exc:
        if str(exc.status) == "404":
            return None
        raise _storage_unavailable() from exc
    except Exception as exc:
        raise _storage_unavailable() from exc


def _text(result: Any, *keys: str) -> str:
    """storage3 has answered in both snake_case and camelCase, as a dict and as an object."""
    for key in keys:
        value = result.get(key) if isinstance(result, dict) else getattr(result, key, None)
        if isinstance(value, str) and value:
            return value
    raise _storage_unavailable()


def require_own_document_path(kind: PrivateDocumentKind, *, vendor_id: str, path: str) -> None:
    shape = f"{re.escape(kind.folder)}/{re.escape(vendor_id)}/{re.escape(kind.name)}-[0-9a-f]{{32}}"
    if re.fullmatch(shape, path) is None:
        raise AppError(
            code="document_invalid",
            message="This document was not uploaded by this shop",
            http_status=422,
        )


def require_stored_document(
    service_client: ServiceRoleClient, kind: PrivateDocumentKind, *, vendor_id: str, path: str
) -> None:
    """Refuse a path outside the shop's own folder, or one with no file behind it."""
    require_own_document_path(kind, vendor_id=vendor_id, path=path)
    if not _from_storage(lambda: service_client.client.storage.from_(kind.bucket).exists(path)):
        raise AppError(
            code="document_missing",
            message="The document has not been uploaded",
            http_status=422,
        )


def sign_document_upload(
    service_client: ServiceRoleClient, kind: PrivateDocumentKind, *, vendor_id: str
) -> SignedUpload:
    """An upload slot for one new file. It cannot replace a file that is already stored."""
    path = f"{kind.folder}/{vendor_id}/{kind.name}-{uuid.uuid4().hex}"
    result = _from_storage(
        lambda: service_client.client.storage.from_(kind.bucket).create_signed_upload_url(path)
    )
    return SignedUpload(
        bucket=kind.bucket,
        path=path,
        token=_text(result, "token"),
        signed_url=_text(result, "signed_url", "signedUrl"),
    )


def sign_document_link(
    service_client: ServiceRoleClient, kind: PrivateDocumentKind, *, vendor_id: str, path: str
) -> DocumentLink:
    """A short link for staff. Check the viewer and record the view before calling this."""
    require_own_document_path(kind, vendor_id=vendor_id, path=path)
    # Taken first, so the time shown is never later than the real end of the link.
    expires_at = datetime.now(UTC) + timedelta(seconds=DOCUMENT_LINK_TTL_SECONDS)
    result = _from_storage(
        lambda: service_client.client.storage.from_(kind.bucket).create_signed_url(
            path, DOCUMENT_LINK_TTL_SECONDS
        )
    )
    if result is None:
        raise AppError(
            code="document_missing",
            message="The document is no longer stored",
            http_status=404,
        )
    return DocumentLink(
        signed_url=_text(result, "signedURL", "signedUrl", "signed_url"), expires_at=expires_at
    )
