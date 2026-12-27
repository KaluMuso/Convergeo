"""Stop marketing email from the link in a weekly picks email (no sign-in).

The signed token is the only authority. It works whether or not the emails are switched on,
so a link in an email that already went out never stops working. Only "Send me offers" is
switched off (which also stops price-drop emails); every other preference stays as it is.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from app.core.ratelimit_policies import enforce_registered_policy
from app.deps import get_supabase_client
from app.errors import AppError
from app.services.notifications.alert_unsubscribe import (
    MARKETING_PURPOSE,
    read_unsubscribe_token,
    unsubscribe_page_url,
)
from app.services.notifications.weekly_picks_email import MARKETING_UNSUBSCRIBE_PATH
from app.services.profile_consent import update_profile_if_unchanged
from fastapi import APIRouter, Depends, Query
from fastapi.responses import RedirectResponse
from pydantic import BaseModel

router = APIRouter(
    prefix="/marketing-email",
    tags=["marketing-unsubscribe"],
    dependencies=[Depends(enforce_registered_policy)],
)

Token = Annotated[str, Query(max_length=200)]


class MarketingUnsubscribeOut(BaseModel):
    status: Literal["off"] = "off"


def _user_id(token: str) -> str:
    user_id = read_unsubscribe_token(token, purpose=MARKETING_PURPOSE)
    if user_id is None:
        raise AppError(code="not_found", message="This link does not work", http_status=404)
    return user_id


def _withdraw(row: dict[str, Any]) -> dict[str, Any] | None:
    """Same result as switching "Send me offers" off in the account."""
    prefs = row.get("notif_prefs")
    if not isinstance(prefs, dict) or not prefs.get("marketing_email"):
        return None
    kept = {k: v for k, v in prefs.items() if not k.startswith("marketing_email_opt_in_")}
    return {"notif_prefs": {**kept, "marketing_email": False}}


@router.get("/unsubscribe", status_code=303, response_class=RedirectResponse)
def open_marketing_unsubscribe_page(token: Token = "") -> RedirectResponse:
    """Changes nothing: mail scanners open links. Sends a person to the page with the button."""
    _user_id(token)
    return RedirectResponse(
        unsubscribe_page_url(token, MARKETING_UNSUBSCRIBE_PATH), status_code=303
    )


@router.post("/unsubscribe", response_model=MarketingUnsubscribeOut)
def unsubscribe_marketing(
    supabase: Annotated[Any, Depends(get_supabase_client)],
    token: Token = "",
) -> MarketingUnsubscribeOut:
    """Withdraw marketing email consent. Repeating it, or a deleted account, is harmless."""
    update_profile_if_unchanged(supabase.client, _user_id(token), _withdraw)
    return MarketingUnsubscribeOut()
