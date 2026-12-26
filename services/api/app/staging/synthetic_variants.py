"""Size and colour fixture for the staging seed (issue #1615).

Written through ``public.vendor_replace_listing_variants()``, the same write path
the vendor API uses, so a re-seed keeps the group, value and variant ids and the
listing stock stays equal to the sum of its variant stock.
"""

from __future__ import annotations

import json
from typing import Any

VARIANT_LISTING_ID = "f1000000-0000-4000-8000-000000000006"

VARIANT_GROUPS: tuple[dict[str, Any], ...] = (
    {"name": "Size", "display": "pill", "values": [{"label": "S"}, {"label": "M"}, {"label": "L"}]},
    {
        "name": "Colour",
        "display": "swatch",
        "values": [
            {"label": "Black", "swatch_hex": "#1F2937"},
            {"label": "Blue", "swatch_hex": "#1D4ED8"},
        ],
    },
)

# Deliberately uneven so every picker state can be checked: (L, Black) is sold
# out, (L, Blue) costs more, and (S, Blue) is not offered at all.
VARIANTS: tuple[dict[str, Any], ...] = (
    {"options": ["S", "Black"], "stock_qty": 6, "price_ngwee": None},
    {"options": ["M", "Black"], "stock_qty": 8, "price_ngwee": None},
    {"options": ["M", "Blue"], "stock_qty": 5, "price_ngwee": None},
    {"options": ["L", "Black"], "stock_qty": 0, "price_ngwee": None},
    {"options": ["L", "Blue"], "stock_qty": 3, "price_ngwee": 11_500},
)

VARIANT_STOCK_TOTAL = sum(int(variant["stock_qty"]) for variant in VARIANTS)


def _jsonb(value: object) -> str:
    return "'" + json.dumps(value).replace("'", "''") + "'::jsonb"


def build_variants_sql() -> str:
    """One statement, run inside the seed transaction after the listing upsert."""
    return (
        "SELECT public.vendor_replace_listing_variants("
        f"'{VARIANT_LISTING_ID}', {_jsonb(VARIANT_GROUPS)}, {_jsonb(VARIANTS)});"
    )
