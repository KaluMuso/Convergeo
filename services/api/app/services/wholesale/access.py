"""Who is priced as a wholesale buyer in cart and checkout.

Single seam used by every cart / checkout / order-create path. Wholesale MOQ and
tier pricing apply only when ALL hold: the ``wholesale_buyer`` flag is ON, the
caller is signed in, and their ``business_buyers`` application is ``verified``.
Anyone else is priced at retail and wholesale listings stay unavailable to them
(D36 non-disclosing). Fails closed on any read error.
"""

from __future__ import annotations

import logging
from typing import Annotated, Any

from app.deps import get_supabase_client
from app.services.business.access import (
    ServiceRoleClient,
    _optional_current_user,
    resolve_business_eligibility,
)
from app.services.wholesale.flag import wholesale_buyer_enabled
from fastapi import Depends, Request
from fastapi.concurrency import run_in_threadpool

logger = logging.getLogger(__name__)


def wholesale_pricing_eligible(service: Any, user_id: str | None) -> bool:
    if not user_id:
        return False
    try:
        if not wholesale_buyer_enabled(service):
            return False
        return resolve_business_eligibility(user_id, service).eligible
    except Exception:
        logger.warning("wholesale_eligibility_read_failed", exc_info=True)
        return False


async def get_wholesale_buyer(
    request: Request,
    service: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> bool:
    """FastAPI dependency: is THIS request's caller priced as a wholesale buyer."""
    user = await _optional_current_user(request)
    if user is None:
        return False
    return await run_in_threadpool(wholesale_pricing_eligible, service, user.id)
