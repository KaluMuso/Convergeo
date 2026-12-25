"""New-order and accept-reminder alerts for the vendor phone app (flag ``vendor_order_push``).

n8n calls ``POST /internal/dispatch/vendor-push-tick`` every minute. Each tick:

1. queues one ``vendor_push_deliveries`` row per waiting order and live phone
   (``public.vendor_order_push_enqueue``, once only per order, phone and kind);
2. sends due rows through Expo's push service, retrying transient failures;
3. reads Expo receipts and revokes phones Expo reports as unregistered.

Off unless the flag is on. The text is fixed: it shows on a locked screen, so it
never carries a buyer's name, phone or address, an amount or an item. The only
data sent is the order id the app opens on tap.

``EXPO_PUSH_ACCESS_TOKEN`` is needed only if push security is turned on in the
Expo account.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Final, Protocol

import httpx
from app.services.coupons.store import flag_enabled

logger = logging.getLogger(__name__)

TABLE: Final = "vendor_push_deliveries"
FLAG: Final = "vendor_order_push"
ACCESS_TOKEN_ENV: Final = "EXPO_PUSH_ACCESS_TOKEN"
SEND_URL: Final = "https://exp.host/--/api/v2/push/send"
RECEIPTS_URL: Final = "https://exp.host/--/api/v2/push/getReceipts"
CHANNEL_ID: Final = "new-orders"  # must match the app's Android channel
BATCH_SIZE: Final = 100  # Expo's per-request maximum
RECEIPT_BATCH_SIZE: Final = 300
MAX_ATTEMPTS: Final = 5
BACKOFF_BASE_SECONDS: Final = 60
CLAIM_LEASE_SECONDS: Final = 300
SEND_TIMEOUT_SECONDS: Final = 10.0
#: An alert still unsent after this long is no longer news.
MAX_AGE: Final = timedelta(hours=6)
STALE_DEVICE: Final = timedelta(days=14)
RECEIPT_AFTER: Final = timedelta(minutes=15)
RECEIPT_KEPT: Final = timedelta(hours=24)

#: kind -> locale -> (title, body). Bemba and Nyanja fall back to English.
MESSAGES: Final[dict[str, dict[str, tuple[str, str]]]] = {
    "new_order": {
        "en": ("New order", "Open the app to accept it."),
        "fr": ("Nouvelle commande", "Ouvrez l'application pour l'accepter."),
        "zh": ("新订单", "打开应用接单。"),
    },
    "accept_reminder": {
        "en": ("Order still waiting", "Open the app to accept it."),
        "fr": ("Commande en attente", "Ouvrez l'application pour l'accepter."),
        "zh": ("订单仍在等待", "打开应用接单。"),
    },
}


class SupabaseService(Protocol):
    @property
    def client(self) -> Any: ...


class PushError(Exception):
    """The whole request failed. ``retryable`` means try the same rows later."""

    def __init__(self, code: str, *, retryable: bool) -> None:
        super().__init__(code)
        self.code = code
        self.retryable = retryable


class PushTransport(Protocol):
    async def send(self, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """One ticket per message, in order."""
        ...

    async def receipts(self, ticket_ids: list[str]) -> dict[str, dict[str, Any]]: ...


class ExpoTransport:
    def __init__(
        self, *, access_token: str | None = None, client: httpx.AsyncClient | None = None
    ) -> None:
        self._token = access_token
        self._client = client

    @classmethod
    def from_env(cls) -> ExpoTransport:
        return cls(access_token=os.environ.get(ACCESS_TOKEN_ENV, "").strip() or None)

    async def _post(self, url: str, body: Any) -> Any:
        headers = {"Accept": "application/json"}
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        try:
            if self._client is not None:
                response = await self._client.post(url, json=body, headers=headers)
            else:
                async with httpx.AsyncClient(timeout=SEND_TIMEOUT_SECONDS) as client:
                    response = await client.post(url, json=body, headers=headers)
        except httpx.HTTPError as exc:
            raise PushError("network_error", retryable=True) from exc
        status = response.status_code
        if status != 200:
            if status in (401, 403):
                # A wrong or missing access token is ours to fix: keep the alerts.
                logger.warning("vendor_push: Expo rejected the access token (HTTP %s)", status)
            raise PushError(f"http_{status}", retryable=status in (401, 403, 429) or status >= 500)
        try:
            return response.json()["data"]
        except (ValueError, KeyError, TypeError) as exc:
            raise PushError("bad_response", retryable=True) from exc

    async def send(self, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        data = await self._post(SEND_URL, messages)
        if not isinstance(data, list) or len(data) != len(messages):
            raise PushError("bad_response", retryable=True)
        return [t if isinstance(t, dict) else {} for t in data]

    async def receipts(self, ticket_ids: list[str]) -> dict[str, dict[str, Any]]:
        data = await self._post(RECEIPTS_URL, {"ids": ticket_ids})
        if not isinstance(data, dict):
            raise PushError("bad_response", retryable=True)
        return {str(k): v for k, v in data.items() if isinstance(v, dict)}


@dataclass(slots=True)
class VendorPushStats:
    queued: int = 0
    sent: int = 0
    retried: int = 0
    failed: int = 0
    skipped: int = 0
    revoked: int = 0
    reason: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def build_message(*, token: str, order_id: str, kind: str, locale: str | None) -> dict[str, Any]:
    texts = MESSAGES[kind]
    language = (locale or "").strip().lower().replace("_", "-").split("-", 1)[0]
    title, body = texts.get(language, texts["en"])
    return {
        "to": token,
        "title": title,
        "body": body,
        "data": {"orderId": order_id},
        "channelId": CHANNEL_ID,
        "priority": "high",
        "sound": "default",
        "ttl": int(MAX_AGE.total_seconds()),
    }


def _error_code(ticket: dict[str, Any]) -> str | None:
    details = ticket.get("details")
    return str(details.get("error")) if isinstance(details, dict) else None


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    return [r for r in data if isinstance(r, dict)] if isinstance(data, list) else []


def _parse_ts(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


class VendorPushDispatcher:
    def __init__(self, service: SupabaseService, transport: PushTransport) -> None:
        self._client = service.client
        self._transport = transport

    def _by_id(self, table: str, columns: str, ids: Sequence[Any]) -> dict[str, dict[str, Any]]:
        wanted = sorted({str(i) for i in ids if i})
        if not wanted:
            return {}
        rows = _rows(self._client.table(table).select(columns).in_("id", wanted).execute())
        return {str(r.get("id")): r for r in rows}

    def _update(self, row_id: str, values: dict[str, Any]) -> None:
        self._client.table(TABLE).update(values).eq("id", row_id).execute()

    def _claim(self, row: dict[str, Any], now: datetime) -> int | None:
        """Compare-and-set on ``attempts`` so two ticks never send the same row."""
        attempts = int(row.get("attempts") or 0)
        claimed = _rows(
            self._client.table(TABLE)
            .update(
                {
                    "status": "sending",
                    "attempts": attempts + 1,
                    "next_attempt_at": (now + timedelta(seconds=CLAIM_LEASE_SECONDS)).isoformat(),
                }
            )
            .eq("id", row["id"])
            .eq("attempts", attempts)
            .in_("status", ["pending", "sending"])
            .execute()
        )
        return attempts + 1 if claimed else None

    def _revoke(self, device: dict[str, Any], *, seen_before: datetime) -> None:
        # Not if the app has registered this token again since the alert was sent.
        (
            self._client.table("device_tokens")
            .update({"revoked_at": datetime.now(UTC).isoformat()})
            .eq("id", device["id"])
            .eq("token", device["token"])
            .lte("last_seen_at", seen_before.isoformat())
            .execute()
        )

    def _prepare(self, now: datetime, stats: VendorPushStats) -> list[dict[str, Any]]:
        """Claimed rows that are still worth sending, each with its message."""
        due = _rows(
            self._client.table(TABLE)
            .select("id, order_id, device_token_id, kind, attempts, created_at")
            .in_("status", ["pending", "sending"])
            .lte("next_attempt_at", now.isoformat())
            .order("next_attempt_at")
            .limit(BATCH_SIZE)
            .execute()
        )
        orders = self._by_id("orders", "id, status, vendor_id", [r["order_id"] for r in due])
        devices = self._by_id(
            "device_tokens",
            "id, token, user_id, vendor_id, revoked_at, last_seen_at",
            [r["device_token_id"] for r in due],
        )
        vendors = self._by_id(
            "vendors", "id, owner_user_id", [o.get("vendor_id") for o in orders.values()]
        )
        locales = self._by_id(
            "profiles", "id, locale", [d.get("user_id") for d in devices.values()]
        )

        ready: list[dict[str, Any]] = []
        for row in due:
            order = orders.get(str(row["order_id"]))
            device = devices.get(str(row["device_token_id"]))
            vendor = vendors.get(str(order.get("vendor_id"))) if order else None
            created = _parse_ts(row.get("created_at"))
            seen = _parse_ts(device.get("last_seen_at")) if device else None
            skip: str | None = None
            if order is None or order.get("status") != "placed":
                skip = "order_moved_on"
            elif (
                device is None
                or device.get("revoked_at") is not None
                or seen is None
                or now - seen >= STALE_DEVICE
                or vendor is None
                or str(device.get("vendor_id")) != str(order.get("vendor_id"))
                or str(device.get("user_id")) != str(vendor.get("owner_user_id"))
            ):
                skip = "device_gone"
            elif created is not None and now - created > MAX_AGE:
                skip = "stale"
            if skip is not None:
                self._update(str(row["id"]), {"status": "skipped", "last_error": skip})
                stats.skipped += 1
                continue
            assert device is not None
            if int(row.get("attempts") or 0) >= MAX_ATTEMPTS:
                # A tick died after sending but before recording it, too many times.
                self._update(str(row["id"]), {"status": "failed", "last_error": "gave_up"})
                stats.failed += 1
                continue
            attempts = self._claim(row, now)
            if attempts is None:
                continue  # another tick owns it
            profile = locales.get(str(device.get("user_id")))
            ready.append(
                {
                    "id": str(row["id"]),
                    "attempts": attempts,
                    "device": device,
                    "message": build_message(
                        token=str(device["token"]),
                        order_id=str(row["order_id"]),
                        kind=str(row["kind"]),
                        locale=profile.get("locale") if profile else None,
                    ),
                }
            )
        return ready

    def _retry_or_fail(
        self, item: dict[str, Any], code: str, now: datetime, stats: VendorPushStats
    ) -> None:
        if item["attempts"] >= MAX_ATTEMPTS:
            self._fail(item, code, stats)
            return
        delay = BACKOFF_BASE_SECONDS * 2 ** (item["attempts"] - 1)
        self._update(
            item["id"],
            {
                "status": "pending",
                "last_error": code,
                "next_attempt_at": (now + timedelta(seconds=delay)).isoformat(),
            },
        )
        stats.retried += 1

    def _fail(self, item: dict[str, Any], code: str, stats: VendorPushStats) -> None:
        self._update(item["id"], {"status": "failed", "last_error": code})
        stats.failed += 1

    async def _deliver(
        self, items: list[dict[str, Any]], now: datetime, stats: VendorPushStats
    ) -> None:
        try:
            tickets = await self._transport.send([i["message"] for i in items])
        except PushError as exc:
            if exc.retryable:
                for item in items:
                    self._retry_or_fail(item, exc.code, now, stats)
            elif len(items) > 1:
                # One bad token (another Expo project's) rejects the whole request:
                # send one by one so it cannot block the other shops.
                for item in items:
                    await self._deliver([item], now, stats)
            else:
                self._fail(items[0], exc.code, stats)
            return
        for item, ticket in zip(items, tickets, strict=True):
            try:
                self._record(item, ticket, now, stats)
            except Exception:
                # The row stays claimed and is picked up after the lease; the
                # other results are still written.
                logger.exception("vendor_push: could not record a result")

    def _record(
        self,
        item: dict[str, Any],
        ticket: dict[str, Any],
        now: datetime,
        stats: VendorPushStats,
    ) -> None:
        if ticket.get("status") == "ok":
            self._update(
                item["id"],
                {
                    "status": "sent",
                    "ticket_id": ticket.get("id"),
                    "sent_at": now.isoformat(),
                    "last_error": None,
                },
            )
            stats.sent += 1
        elif _error_code(ticket) == "DeviceNotRegistered":
            self._revoke(item["device"], seen_before=now)
            self._fail(item, "device_not_registered", stats)
            stats.revoked += 1
        elif _error_code(ticket) == "MessageRateExceeded":
            self._retry_or_fail(item, "rate_exceeded", now, stats)
        else:
            logger.warning("vendor_push: Expo refused a message (%s)", _error_code(ticket))
            self._fail(item, "rejected", stats)

    async def _check_receipts(self, now: datetime, stats: VendorPushStats) -> None:
        rows = _rows(
            self._client.table(TABLE)
            .select("id, device_token_id, ticket_id, sent_at")
            .eq("status", "sent")
            .is_("receipt_checked_at", "null")
            .lte("sent_at", (now - RECEIPT_AFTER).isoformat())
            .gte("sent_at", (now - RECEIPT_KEPT).isoformat())
            .order("sent_at")
            .limit(RECEIPT_BATCH_SIZE)
            .execute()
        )
        rows = [r for r in rows if r.get("ticket_id")]
        if not rows:
            return
        try:
            receipts = await self._transport.receipts([str(r["ticket_id"]) for r in rows])
        except PushError as exc:
            logger.warning("vendor_push: could not read receipts (%s)", exc.code)
            return
        devices = self._by_id("device_tokens", "id, token", [r["device_token_id"] for r in rows])
        for row in rows:
            receipt = receipts.get(str(row["ticket_id"]))
            if receipt is None:
                continue  # not ready yet
            values: dict[str, Any] = {"receipt_checked_at": now.isoformat()}
            if receipt.get("status") == "error":
                code = _error_code(receipt)
                values["status"] = "failed"
                if code == "DeviceNotRegistered":
                    values["last_error"] = "device_not_registered"
                    device = devices.get(str(row["device_token_id"]))
                    sent_at = _parse_ts(row.get("sent_at"))
                    if device is not None and sent_at is not None:
                        self._revoke(device, seen_before=sent_at)
                        stats.revoked += 1
                else:
                    # InvalidCredentials / MismatchSenderId mean the Expo or Firebase
                    # setup is wrong: every alert will fail until it is fixed.
                    logger.warning("vendor_push: delivery failed (%s)", code)
                    values["last_error"] = "delivery_failed"
            self._update(str(row["id"]), values)

    async def run(self, *, now: datetime | None = None) -> VendorPushStats:
        current = now or datetime.now(UTC)
        stats = VendorPushStats()
        queued = self._client.rpc("vendor_order_push_enqueue", {}).execute()
        stats.queued = int(getattr(queued, "data", 0) or 0)
        items = self._prepare(current, stats)
        if items:
            await self._deliver(items, current, stats)
        await self._check_receipts(current, stats)
        return stats


async def run_vendor_push_batch(
    service: SupabaseService,
    *,
    transport: PushTransport | None = None,
    now: datetime | None = None,
) -> VendorPushStats:
    """One sweeper tick. Does nothing at all unless the flag is on."""
    if not flag_enabled(service, FLAG):
        return VendorPushStats(reason="flag_off")
    dispatcher = VendorPushDispatcher(service, transport or ExpoTransport.from_env())
    return await dispatcher.run(now=now)
