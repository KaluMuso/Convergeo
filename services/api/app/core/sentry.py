"""Sentry initialisation + PII scrubbing for the Vergeo5 API.

The scrubber (`scrub`) is the core invariant of this module: no phone number,
street/landmark address, email, auth token, cookie, payment payload, service-role
key, or webhook signature may ever leave the process inside a Sentry event or
breadcrumb. It runs on BOTH the event body (`before_send`) and every breadcrumb
(`before_breadcrumb`).

`init_sentry` is a strict no-op when `SENTRY_DSN` is unset, so development and CI never
talk to Sentry and never need a DSN. Live capture is founder-gated on a real DSN.
"""

from __future__ import annotations

import logging
import re
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from app.settings import Settings

logger = logging.getLogger(__name__)

# --- Redaction markers (stable — asserted by tests) --------------------------
REDACTED = "[redacted]"
EMAIL_MASK = "[redacted-email]"
PHONE_MASK = "[redacted-phone]"
TOKEN_MASK = "[redacted-token]"
ID_MASK = "[redacted-id]"
QUERY_MASK = "[redacted-query]"

# Keys whose VALUE is PII/secret regardless of content — redacted wholesale.
# Matched case-insensitively as a substring of the key.
_SENSITIVE_KEY_PARTS: tuple[str, ...] = (
    "phone",
    "msisdn",
    "mobile",
    "tel",
    "email",
    "address",
    "street",
    "landmark",
    "gps",
    "latitude",
    "longitude",
    "coordinate",
    "token",
    "authorization",
    "password",
    "passwd",
    "secret",
    "api_key",
    "apikey",
    "otp",
    "pin",
    "cookie",
    "set-cookie",
    "refresh",
    "access_token",
    "refresh_token",
    "service_role",
    "service-role",
    "webhook_signature",
    "x-lenco-signature",
    "signature",
    "card_number",
    "pan",
    "cvv",
    "cvc",
    "payment_payload",
    "encrypted_payload",
    "lenco",
    "nrc",
    "birth",
    "dob",
    "full_name",
    "fullname",
    "first_name",
    "firstname",
    "last_name",
    "lastname",
    "legal_name",
    "legalname",
    "display_name",
    "displayname",
    "account_name",
    "accountname",
    "holder_name",
    "holdername",
    "contact_name",
    "contactname",
    "customer_name",
    "customername",
    "recipient_name",
    "recipientname",
    "buyer_name",
    "buyername",
)

# Exact keys (lower case) that carry raw request or stack-frame values.
_SENSITIVE_KEYS: frozenset[str] = frozenset({"vars", "query_string", "http.query", "http.fragment"})

# Value-level patterns applied to free-text strings.
_TOKEN_RE = re.compile(
    r"(?i)bearer\s+[A-Za-z0-9._\-]+"  # `Bearer <jwt|opaque>`
    r"|\beyJ[A-Za-z0-9_\-]{1,1024}\.[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\b"  # bare JWT
    # Prefixed provider keys. The digit lookahead keeps snake_case identifiers readable;
    # it is bounded because this runs on caller-controlled text.
    r"|\bsb_secret_[A-Za-z0-9_\-]{16,}"
    r"|\bsk_(?:live|test)_[A-Za-z0-9]{16,}"
    r"|\b(?:sk[-_]|re_)(?=[A-Za-z_\-]{0,64}\d)[A-Za-z0-9_\-]{16,}"
    r"|\bcloudinary://[^\s\"'<>]+",
    re.ASCII,
)
# Credentials inside any URL: scheme://user:password@host (the user may be empty).
_URL_CREDENTIALS_RE = re.compile(
    r"(\b[A-Za-z][A-Za-z0-9+.\-]{0,20}://)[^\s/@:\"']*:[^\s/@\"']+@", re.ASCII
)
# Query strings and fragments hold filters, signed-link tokens and sign-in tokens.
_URL_QUERY_RE = re.compile(
    r"(\b(?:https?|wss?)://[^\s?#\"'<>]{1,2048})[?#][^\s\"'<>]+", re.IGNORECASE | re.ASCII
)
# The same for a bare request target, as access logs print it: GET /path?query
_PATH_QUERY_RE = re.compile(r"(?<![^\s\"'(=])(/[^\s?#\"'<>]{0,512})\?[^\s\"'<>]+")
# National registration card number, plain or URL-encoded slashes.
_NRC_RE = re.compile(r"(?<!\d)\d{6}(?:/|%2[Ff])\d{2}(?:/|%2[Ff])\d(?!\d)")
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]{1,64}@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
# Separator between phone digits: optional ")" then one of space / NBSP / dot / dash / slash / "+"
# (form-encoded space) / "%20". Keep in lockstep with packages/observability/src/scrub.ts; the
# shared fixture packages/observability/src/phone-fixtures.json is asserted by both test suites.
_SEP = r"\)?(?:[ .\-\u00a0/+]|%20)?"
_PHONE_RE = re.compile(
    r"\+260\d{9}"  # Zambia E.164
    r"|(?<!\d)0\d{9}(?!\d)"  # Zambia local (0977xxxxxx)
    r"|\+\d{10,15}"  # generic international E.164
    # +260 97 000 0000, (+260) 97-000-0000, %2B260%20..., 00260 977 ... (00 needs a left boundary)
    rf"|\(?(?:\+|%2[Bb]|(?<![\w.\-])00)\d{{1,3}}\)?(?:{_SEP}\d){{8,12}}(?!\d)"
    # any 10-digit local grouping: 097-000-0000, 0977 123 456, (0977) 123 456, 0211 123456
    rf"|(?<![\w.\-])\(?0(?:{_SEP}\d){{9}}(?!\d)"
    # 260 977 123 456 and 260977123456 (no plus)
    rf"|(?<!\d)260(?:{_SEP}\d){{9}}(?!\d)"
)
# Postgres quotes row values in constraint errors. Values may hold newlines and brackets,
# so match up to the sentence that follows; without one, mask to the end.
_PG_ROW_RE = re.compile(
    r"(Failing row contains )\((?:.{0,8192}?\)(?=\.(?:\n|$|[\"'\\]))|.*)", re.DOTALL
)
_PG_KEY_RE = re.compile(
    r"([Kk]ey \([^\n]{1,200}?\)=)\("
    r"(?:.{0,4096}?\)(?= (?:already exists|is not present|is still referenced"
    r"|is duplicated|conflicts with)|\.(?:\n|$|[\"'\\]))|[^\n]*)",
    re.DOTALL,
)


def _mask_database_rows(text: str) -> str:
    text = _PG_ROW_RE.sub(rf"\1({REDACTED})", text)
    return _PG_KEY_RE.sub(rf"\1({REDACTED})", text)


# Hard cap on any single scrubbed string. The SDK already truncates values to ~1 KB before
# before_send; this bounds worst-case regex time if a longer string ever reaches us.
# Keep in lockstep with scrub.ts.
MAX_TEXT_LEN = 8192
TRUNCATED_MARK = "[truncated]"


def _scrub_text(text: str) -> str:
    """Mask PII patterns inside a free-text string. Order matters: quoted database
    rows, tokens and URLs first (they can embed the rest), then emails, ID and phone
    numbers."""
    if len(text) > MAX_TEXT_LEN:
        text = text[:MAX_TEXT_LEN] + TRUNCATED_MARK
    text = _mask_database_rows(text)
    text = _TOKEN_RE.sub(TOKEN_MASK, text)
    text = _URL_CREDENTIALS_RE.sub(rf"\1{TOKEN_MASK}@", text)
    text = _URL_QUERY_RE.sub(rf"\1?{QUERY_MASK}", text)
    text = _PATH_QUERY_RE.sub(rf"\1?{QUERY_MASK}", text)
    text = _EMAIL_RE.sub(EMAIL_MASK, text)
    text = _NRC_RE.sub(ID_MASK, text)
    text = _PHONE_RE.sub(PHONE_MASK, text)
    return text


def scrub_lines(text: str) -> str:
    """Scrub multi-line text (a traceback) line by line, so the length cap applies to
    each line and the exception at the end is kept. Database rows go first because their
    values can span lines."""
    return "\n".join(_scrub_text(line) for line in _mask_database_rows(text).split("\n"))


def _key_is_sensitive(key: str) -> bool:
    lowered = key.lower()
    return lowered in _SENSITIVE_KEYS or any(part in lowered for part in _SENSITIVE_KEY_PARTS)


def scrub(obj: Any) -> Any:
    """Recursively scrub PII from an arbitrary JSON-like structure.

    - dict: a key that names PII/secret has its whole value redacted; other
      values are recursed into.
    - list/tuple: every item is scrubbed.
    - str: PII patterns (email/phone/token) are masked in place.
    - other scalars: returned unchanged.
    """
    if isinstance(obj, dict):
        scrubbed: dict[Any, Any] = {}
        for key, value in obj.items():
            if isinstance(key, str) and _key_is_sensitive(key):
                scrubbed[key] = REDACTED
            else:
                scrubbed[key] = scrub(value)
        return scrubbed
    if isinstance(obj, (list, tuple)):
        return [scrub(item) for item in obj]
    if isinstance(obj, str):
        return _scrub_text(obj)
    return obj


def _scrub_or_drop(payload: dict[str, Any], kind: str) -> dict[str, Any] | None:
    """Fail closed: if scrubbing raises for ANY reason (deep nesting, bad input, a regex
    bug), drop the whole event/breadcrumb rather than send it unscrubbed. Never logs the
    payload."""
    try:
        return scrub(payload)  # type: ignore[no-any-return]
    except Exception:  # noqa: BLE001 - deliberate catch-all, fail closed
        logger.warning("sentry_scrub_failed_dropped", extra={"kind": kind})
        return None


def before_send(
    event: dict[str, Any], _hint: dict[str, Any] | None = None
) -> dict[str, Any] | None:
    """Sentry `before_send` hook — scrub the entire event body (None = drop on failure)."""
    return _scrub_or_drop(event, "event")


def before_send_transaction(
    event: dict[str, Any], _hint: dict[str, Any] | None = None
) -> dict[str, Any] | None:
    """Same scrubbing for transaction events (only emitted when traces_sample_rate > 0)."""
    return _scrub_or_drop(event, "transaction")


def before_breadcrumb(
    crumb: dict[str, Any], _hint: dict[str, Any] | None = None
) -> dict[str, Any] | None:
    """Sentry `before_breadcrumb` hook — scrub each breadcrumb (None = drop on failure)."""
    return _scrub_or_drop(crumb, "breadcrumb")


def bind_request_scope(
    *,
    request_id: str,
    route: str,
    release: str | None = None,
    order_id: str | None = None,
    payment_id: str | None = None,
) -> None:
    """Attach non-sensitive tags to the current Sentry scope (no-op if SDK inactive)."""
    try:
        import sentry_sdk
    except ImportError:  # pragma: no cover
        return

    scope = sentry_sdk.get_current_scope()
    scope.set_tag("application", "api")
    scope.set_tag("request_id", request_id)
    scope.set_tag("route", route)
    if release:
        scope.set_tag("release_sha", release)
    # Only opaque encoded IDs (ord-*, pay-*) — never phones/emails.
    if order_id and order_id.startswith("ord-"):
        scope.set_tag("order_id", order_id)
    if payment_id and payment_id.startswith("pay-"):
        scope.set_tag("payment_id", payment_id)


def init_sentry(settings: Settings) -> bool:
    """Initialise Sentry from settings. No-op (returns False) when no DSN is set,
    so dev/CI never emit events and no DSN is required. Returns True when init ran."""
    dsn = settings.sentry_dsn
    if not dsn:
        return False

    import sentry_sdk

    release = settings.sentry_release or settings.git_sha or None
    environment = settings.sentry_environment or settings.env

    sentry_sdk.init(
        dsn=dsn,
        environment=environment,
        release=release,
        # PII scrubbing invariant — both hooks are mandatory.
        before_send=before_send,  # type: ignore[arg-type]
        before_send_transaction=before_send_transaction,  # type: ignore[arg-type]
        before_breadcrumb=before_breadcrumb,
        # Never let the SDK attach request bodies / headers / cookies itself.
        send_default_pii=False,
        # Local variables hold whatever the failing function held: settings, request
        # bodies, whole rows. The scrubber cannot recognise all of that, so none is sent.
        include_local_variables=False,
        max_request_body_size="never",
        sample_rate=settings.sentry_sample_rate,
        traces_sample_rate=settings.sentry_traces_sample_rate,
        max_breadcrumbs=50,
    )
    sentry_sdk.set_tag("application", "api")
    if release:
        sentry_sdk.set_tag("release_sha", release)
    return True
