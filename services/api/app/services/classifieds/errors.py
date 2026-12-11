"""Map PostgREST / RPC errors for classifieds SQLSTATE messages."""

from __future__ import annotations

from app.errors import AppError
from postgrest.exceptions import APIError

_RPC_CODES: dict[str, tuple[str, int, str]] = {
    "classifieds:disabled": ("feature_disabled", 404, "classifieds.errors.disabled"),
    "classifieds:not_found": ("not_found", 404, "classifieds.errors.notFound"),
    "classifieds:forbidden": ("forbidden", 403, "classifieds.errors.forbidden"),
    "classifieds:vendor_not_verified": (
        "vendor_not_verified",
        403,
        "classifieds.errors.vendorNotVerified",
    ),
    "classifieds:invalid_transition": (
        "invalid_transition",
        409,
        "classifieds.errors.invalidTransition",
    ),
    "classifieds:logbook_required": (
        "logbook_required",
        422,
        "classifieds.errors.logbookRequired",
    ),
    "classifieds:duplicate": ("duplicate_listing", 409, "classifieds.errors.duplicate"),
    "classifieds:whatsapp_required": (
        "whatsapp_required",
        422,
        "classifieds.errors.whatsappRequired",
    ),
    "classifieds:unknown_status": ("invalid_request", 400, "classifieds.errors.invalidRequest"),
}


def map_classifieds_rpc_error(exc: APIError) -> AppError:
    message = str(exc.message or exc)
    for token, (code, status, key) in _RPC_CODES.items():
        if token in message:
            return AppError(
                code=code,
                message=message,
                http_status=status,
                details={"message_key": key},
            )
    return AppError(
        code="classifieds_error",
        message="Classifieds request failed",
        http_status=400,
        details={"message_key": "classifieds.errors.generic"},
    )