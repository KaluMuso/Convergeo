"""Admin catalog CSV import: parse + validate canonical products (no prices, no images).

Pure functions only. The router owns database access. A row never carries a price, stock or
image column: canonical products describe *what an item is*; vendors add price and photos.
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from typing import Any

MAX_CSV_BYTES = 256_000
MAX_CSV_ROWS = 200
MAX_SPEC_PAIRS = 8
MAX_NAME_LEN = 160
MIN_SPEC_PAIRS = 1
NEAR_DUPLICATE_THRESHOLD = 0.6
MAX_BRAND_LEN = 80
MAX_DESCRIPTION_LEN = 1000
MAX_SPEC_KEY_LEN = 40
MAX_SPEC_VALUE_LEN = 120
MAX_ALIAS_LEN = 60
MAX_ALIASES = 10
MAX_SOURCE_VENDOR_LEN = 120
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")

REQUIRED_COLUMNS = frozenset({"name", "category_slug", "vendor_confirmed"})
BASE_COLUMNS = frozenset(
    {
        "name",
        "brand",
        "category_slug",
        "description",
        "aliases",
        "source_vendor",
        "vendor_confirmed",
    }
)
_SPEC_COLUMN = re.compile(r"^spec_(key|value)_([1-9][0-9]?)$")
# Columns that must never reach the catalog: money, stock and media belong to vendor listings.
_FORBIDDEN_FRAGMENTS = ("price", "ngwee", "kwacha", "stock", "image", "photo", "url")

E_UNKNOWN_COLUMN = "catalogImport.errors.unknownColumn"
E_FORBIDDEN_COLUMN = "catalogImport.errors.forbiddenColumn"
E_MISSING_COLUMN = "catalogImport.errors.missingColumn"
E_NAME = "catalogImport.errors.nameInvalid"
E_CATEGORY_UNKNOWN = "catalogImport.errors.categoryUnknown"
E_CATEGORY_PROHIBITED = "catalogImport.errors.categoryProhibited"
E_SPECS_REQUIRED = "catalogImport.errors.specsRequired"
E_SPEC_PAIR = "catalogImport.errors.specPairIncomplete"
E_SPEC_DUPLICATE_KEY = "catalogImport.errors.specKeyDuplicate"
E_FORMULA = "catalogImport.errors.formulaPrefix"
E_TOO_LONG = "catalogImport.errors.fieldTooLong"
E_NOT_CONFIRMED = "catalogImport.errors.vendorNotConfirmed"
E_DUPLICATE_EXISTING = "catalogImport.errors.duplicateExisting"
E_DUPLICATE_IN_FILE = "catalogImport.errors.duplicateInFile"
W_NEAR_DUPLICATE = "catalogImport.warnings.nearDuplicate"


class CatalogImportFileError(ValueError):
    """The whole file is unusable (size, rows, header)."""

    def __init__(self, code: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.details = details or {}


@dataclass(frozen=True, slots=True)
class CategoryInfo:
    id: str
    slug: str
    prohibited: bool


@dataclass(frozen=True, slots=True)
class ExistingProduct:
    id: str
    name: str
    slug: str
    brand: str | None
    category_id: str


@dataclass(slots=True)
class RowResult:
    row: int
    name: str
    brand: str | None
    category_slug: str
    category_id: str | None
    description: str | None
    spec: dict[str, str]
    aliases: list[str]
    source_vendor: str | None
    slug: str
    errors: list[str] = field(default_factory=list)
    warnings: list[dict[str, Any]] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def normalize_name(value: str) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", value.lower()).split())


def slugify(value: str) -> str:
    slug = re.sub(r"[^\w\s-]", "", value.lower())
    slug = re.sub(r"[-\s]+", "-", slug).strip("-")
    return slug[:80] or "product"


def _clean(value: str | None) -> str:
    return (value or "").strip()


def parse_csv(csv_text: str) -> list[dict[str, str]]:
    if len(csv_text.encode("utf-8")) > MAX_CSV_BYTES:
        raise CatalogImportFileError("catalogImport.errors.fileTooLarge", {"max": MAX_CSV_BYTES})
    if "\x00" in csv_text:
        raise CatalogImportFileError("catalogImport.errors.malformed", {"reason": "NUL byte"})
    try:
        return _parse_csv(csv_text)
    except csv.Error as exc:
        raise CatalogImportFileError(
            "catalogImport.errors.malformed", {"reason": str(exc)}
        ) from exc


def _parse_csv(csv_text: str) -> list[dict[str, str]]:
    reader = csv.DictReader(io.StringIO(csv_text.lstrip("﻿")))
    header = [(h or "").strip().lower() for h in (reader.fieldnames or [])]
    if not header:
        raise CatalogImportFileError("catalogImport.errors.emptyFile")
    reader.fieldnames = header
    problems: list[str] = []
    for column in header:
        if any(fragment in column for fragment in _FORBIDDEN_FRAGMENTS):
            problems.append(column)
    if problems:
        raise CatalogImportFileError(E_FORBIDDEN_COLUMN, {"columns": problems})
    unknown = [c for c in header if c not in BASE_COLUMNS and not _SPEC_COLUMN.match(c)]
    if unknown:
        raise CatalogImportFileError(E_UNKNOWN_COLUMN, {"columns": unknown})
    missing = sorted(REQUIRED_COLUMNS - set(header))
    if missing:
        raise CatalogImportFileError(E_MISSING_COLUMN, {"columns": missing})
    rows: list[dict[str, str]] = []
    for raw in reader:
        if None in raw:  # more cells than header
            raise CatalogImportFileError("catalogImport.errors.ragged", {"row": len(rows) + 2})
        row = {k: _clean(v) for k, v in raw.items() if k}
        if not any(row.values()):
            continue
        rows.append(row)
        if len(rows) > MAX_CSV_ROWS:
            raise CatalogImportFileError("catalogImport.errors.tooManyRows", {"max": MAX_CSV_ROWS})
    if not rows:
        raise CatalogImportFileError("catalogImport.errors.emptyFile")
    return rows


def _spec_from_row(row: dict[str, str], errors: list[str]) -> dict[str, str]:
    spec: dict[str, str] = {}
    for index in range(1, MAX_SPEC_PAIRS + 1):
        key = row.get(f"spec_key_{index}", "")
        value = row.get(f"spec_value_{index}", "")
        if not key and not value:
            continue
        if not key or not value:
            errors.append(E_SPEC_PAIR)
            continue
        normalized_key = key.strip().lower()
        if normalized_key in spec:
            errors.append(E_SPEC_DUPLICATE_KEY)
            continue
        spec[normalized_key] = value
    if len(spec) < MIN_SPEC_PAIRS and E_SPEC_PAIR not in errors:
        errors.append(E_SPECS_REQUIRED)
    return spec


def _check_text_fields(
    row: dict[str, str], spec: dict[str, str], aliases: list[str], errors: list[str]
) -> None:
    """Length caps and spreadsheet-formula guard on every free-text cell."""
    limits = (
        (row.get("name", ""), MAX_NAME_LEN),
        (row.get("brand", ""), MAX_BRAND_LEN),
        (row.get("description", ""), MAX_DESCRIPTION_LEN),
        (row.get("source_vendor", ""), MAX_SOURCE_VENDOR_LEN),
    )
    cells: list[tuple[str, int]] = list(limits)
    cells += [(k, MAX_SPEC_KEY_LEN) for k in spec]
    cells += [(v, MAX_SPEC_VALUE_LEN) for v in spec.values()]
    cells += [(a, MAX_ALIAS_LEN) for a in aliases]
    for value, cap in cells:
        if value.startswith(_FORMULA_PREFIXES):
            errors.append(E_FORMULA)
        if len(value) > cap:
            errors.append(E_TOO_LONG)
    if len(aliases) > MAX_ALIASES:
        errors.append(E_TOO_LONG)


def validate_rows(
    rows: list[dict[str, str]],
    *,
    categories: dict[str, CategoryInfo],
    existing: list[ExistingProduct],
    similarity: Any,
) -> list[RowResult]:
    """Validate parsed rows. `similarity(a, b) -> float` mirrors pg_trgm."""
    taken_slugs = {p.slug for p in existing}
    existing_keys = {(normalize_name(p.name), normalize_name(p.brand or "")) for p in existing}
    seen_keys: set[tuple[str, str]] = set()
    results: list[RowResult] = []
    for offset, row in enumerate(rows):
        errors: list[str] = []
        name = row.get("name", "")
        brand = row.get("brand") or None
        if not name or len(name) > MAX_NAME_LEN or (name.isupper() and len(name) > 6):
            errors.append(E_NAME)
        category = categories.get(row.get("category_slug", "").lower())
        if category is None:
            errors.append(E_CATEGORY_UNKNOWN)
        elif category.prohibited:
            errors.append(E_CATEGORY_PROHIBITED)
        if row.get("vendor_confirmed", "").lower() not in {"yes", "y", "true", "1"}:
            errors.append(E_NOT_CONFIRMED)
        spec = _spec_from_row(row, errors)
        aliases = [a.strip() for a in row.get("aliases", "").split(";") if a.strip()]
        _check_text_fields(row, spec, aliases, errors)
        key = (normalize_name(name), normalize_name(brand or ""))
        if name:
            if key in existing_keys:
                errors.append(E_DUPLICATE_EXISTING)
            if key in seen_keys:
                errors.append(E_DUPLICATE_IN_FILE)
            seen_keys.add(key)
        slug = slugify(f"{brand} {name}" if brand and brand.lower() not in name.lower() else name)
        base, counter = slug, 2
        while slug in taken_slugs:
            slug = f"{base}-{counter}"[:90]
            counter += 1
        taken_slugs.add(slug)
        result = RowResult(
            row=offset + 2,
            name=name,
            brand=brand,
            category_slug=row.get("category_slug", ""),
            category_id=category.id if category else None,
            description=row.get("description") or None,
            spec=spec,
            aliases=aliases,
            source_vendor=row.get("source_vendor") or None,
            slug=slug,
            errors=list(dict.fromkeys(errors)),
        )
        if name and category is not None and E_DUPLICATE_EXISTING not in result.errors:
            for product in existing:
                if product.category_id != category.id:
                    continue
                score = similarity(name, product.name)
                if score >= NEAR_DUPLICATE_THRESHOLD:
                    result.warnings.append(
                        {
                            "code": W_NEAR_DUPLICATE,
                            "product_id": product.id,
                            "name": product.name,
                            "similarity": round(float(score), 3),
                        }
                    )
        results.append(result)
    return results
