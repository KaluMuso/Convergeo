"""Turn off one price-drop / back-in-stock alert from the link in its email (no sign-in).

The signed token is the only authority. It works whether or not alert emails or the alert
pages are switched on, so a link in an email that already went out never stops working.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from app.core.ratelimit_policies import enforce_registered_policy
from app.deps import get_supabase_client
from app.errors import AppError
from app.services.notifications.alert_unsubscribe import (
    read_unsubscribe_token,
    unsubscribe_page_url,
)
from fastapi import APIRouter, Depends, Query
from fastapi.responses import RedirectResponse
from pydantic import BaseModel

router = APIRouter(
    prefix="/alerts",
    tags=["alert-unsubscribe"],
    dependencies=[Depends(enforce_registered_policy)],
)

Token = Annotated[str, Query(max_length=200)]


class AlertUnsubscribeOut(BaseModel):
    status: Literal["off"] = "off"


def _alert_id(token: str) -> str:
    alert_id = read_unsubscribe_token(token)
    if alert_id is None:
        raise AppError(code="not_found", message="This link does not work", http_status=404)
    return alert_id


@router.get("/unsubscribe", status_code=303, response_class=RedirectResponse)
def open_unsubscribe_page(token: Token = "") -> RedirectResponse:
    """Changes nothing: mail scanners open links. Sends a person to the page with the button."""
    _alert_id(token)
    return RedirectResponse(unsubscribe_page_url(token), status_code=303)


@router.post("/unsubscribe", response_model=AlertUnsubscribeOut)
def unsubscribe_alert(
    supabase: Annotated[Any, Depends(get_supabase_client)],
    token: Token = "",
) -> AlertUnsubscribeOut:
    """Delete the alert, exactly like removing it in the app. Repeating it is harmless."""
    supabase.client.table("listing_alert_subscriptions").delete().eq(
        "id", _alert_id(token)
    ).execute()
    return AlertUnsubscribeOut()
