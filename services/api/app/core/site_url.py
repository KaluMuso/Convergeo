"""The customer site's (and the API's) own base URL, per environment, for links sent to people.

``PUBLIC_SITE_URL`` wins when set. Otherwise a staging process (``ENV=staging``) links to the
staging customer host, so a test message never points at production; every other process
links to production.
"""

from __future__ import annotations

import os
from typing import Final

from app.core.env_guards import PROD_API_HOST

PROD_SITE_URL: Final = "https://vergeo5.com"
STAGING_SITE_URL: Final = "https://customer.staging.vergeo5.com"
STAGING_API_HOST: Final = "api.staging.vergeo5.com"


def public_site_url() -> str:
    """Customer site base URL without a trailing slash."""
    explicit = os.environ.get("PUBLIC_SITE_URL", "").strip()
    if explicit:
        return explicit.rstrip("/")
    if os.environ.get("ENV", "").strip().lower() == "staging":
        return STAGING_SITE_URL
    return PROD_SITE_URL


def public_api_url() -> str:
    """This API's own base URL without a trailing slash (``PUBLIC_API_HOST`` wins when set)."""
    host = os.environ.get("PUBLIC_API_HOST", "").strip().rstrip("/")
    if not host:
        staging = os.environ.get("ENV", "").strip().lower() == "staging"
        host = STAGING_API_HOST if staging else PROD_API_HOST
    return host if host.startswith("https://") else f"https://{host}"
