"""Fallback queries for when a strict keyword search finds nothing.

``search_rrf`` ANDs every word of the query in its full-text lane (``websearch_to_tsquery``)
and compares the whole query to a title in its trigram lane. Natural shopper phrases
("cheap phone under 2000", "bag of cement", "where can i buy a fridge in lusaka") carry
words no listing contains, so with the semantic lane missing (query vector timed out or
failed) the shopper sees "no results" although the shop has the item.

When the strict call returns nothing we try, in order: (1) the query with filler words and
price phrases removed, (2) common spellings and joined words swapped for the usual one
("tires" -> "tyres", "tshirt" -> "t shirt"), (3) that query without its first word ("gaming
laptop" -> "laptop"; English puts the thing being bought last) and (4) without its last
word ("dell laptop" -> "dell"). The shopper's own words come before any swap, and the first
variant with results wins. Strict matches are never replaced: this runs only on an empty
result.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable

from app.services.search.relevance import tokenize

# Words that describe the shopper's intent, not the item. Place names are here because
# product titles do not carry them ("cement in lusaka").
_PRICE_PHRASE_RE = re.compile(
    r"\b(?:under|below|over|above|around|less than|more than|max|min|budget|upto|up to)\s*"
    r"(?:k|zmw|kw)?\s*\d[\d,]*\b|\b(?:k|zmw|kw)\s*\d[\d,]*\b",
    re.IGNORECASE,
)
logger = logging.getLogger(__name__)

MAX_VARIANTS = 4

# Words that describe the shopper's intent, not the item. Place names are here because
# product titles do not carry them ("cement in lusaka").
FILLER_WORDS = frozenset(
    {
        "a", "an", "the", "of", "for", "in", "at", "on", "to", "from", "with", "and", "or",
        "i", "me", "my", "we", "you", "is", "are", "can", "do", "does", "where", "what",
        "which", "how", "buy", "get", "find", "need", "want", "looking", "sell", "selling",
        "near", "nearby", "around", "best", "good", "cheap", "cheapest", "affordable",
        "price", "prices", "sale", "new", "please", "pls", "any", "some",
        "lusaka", "kitwe", "ndola", "livingstone", "kabwe", "chipata", "zambia",
    }
)  # fmt: skip

# Everyday English spellings and slang that product titles rarely use, mapped to the word
# they do use. Used only on an empty result. (Bemba/Nyanja words live in the ``synonyms``
# table, where a fluent speaker can review them.)
EQUIVALENT_WORDS: dict[str, str] = {
    "tires": "tyres",
    "tire": "tyre",
    "refrigerator": "fridge",
    "refrigerators": "fridge",
    "nappies": "diapers",
    "nappy": "diaper",
    "earphones": "earbuds",
    "earphone": "earbuds",
    "headphones": "earbuds",
    "charga": "charger",
    "chargers": "charger",
    "cellphone": "phone",
    "cellphones": "phone",
    "mobile": "phone",
    "smartphone": "phone",
    "smartphones": "phone",
    "telly": "tv",
    "television": "tv",
    "televisions": "tv",
    "trainers": "sneakers",
    "takkies": "sneakers",
    "couch": "sofa",
    "cellular": "phone",
}
# Words people run together that a title spells apart.
COMPOUND_SPLITS: dict[str, str] = {
    "tshirt": "t shirt",
    "tshirts": "t shirt",
    "powerbank": "power bank",
    "mealiemeal": "mealie meal",
    "earbud": "earbuds",
    "smartwatch": "smart watch",
}


def _normalise(query: str) -> str:
    return " ".join(tokenize(query))


def relaxed_queries(query: str) -> list[str]:
    """Ordered fallback queries, most faithful first. Empty when nothing would differ."""
    original = _normalise(query)
    cleaned = _PRICE_PHRASE_RE.sub(" ", query.lower())
    tokens = [t for t in tokenize(cleaned) if t not in FILLER_WORDS and len(t) >= 2]
    variants: list[str] = []

    def add(parts: list[str]) -> None:
        candidate = " ".join(parts)
        if parts and candidate != original and candidate not in variants:
            variants.append(candidate)

    substituted = [COMPOUND_SPLITS.get(t) or EQUIVALENT_WORDS.get(t) or t for t in tokens]
    add(tokens)
    add(substituted)
    if len(tokens) >= 2:
        add(tokens[1:])  # "gaming laptop" -> "laptop"
        add(tokens[:-1])  # "dell laptop" -> "dell"
    return variants[:MAX_VARIANTS]


def retry_relaxed[T](query: str, search: Callable[[str], list[T]]) -> list[T]:
    """Results of the first fallback query that finds anything; ``[]`` when none does.

    A failing fallback call is logged and skipped: the strict search already succeeded with
    no results, so an error here must never turn that empty answer into a failure.
    """
    for variant in relaxed_queries(query):
        try:
            found = search(variant)
        except Exception:
            logger.warning("relaxed search variant failed", exc_info=True)
            continue
        if found:
            return found
    return []
