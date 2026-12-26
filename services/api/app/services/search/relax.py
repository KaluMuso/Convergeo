"""Fallback queries for when a strict keyword search finds nothing.

``search_rrf`` ANDs every word of the query in its full-text lane (``websearch_to_tsquery``)
and compares the whole query to a title in its trigram lane. Natural shopper phrases
("cheap phone under 2000", "bag of cement", "where can i buy a fridge in lusaka") carry
words no listing contains, so with the semantic lane missing (query vector timed out or
failed) the shopper sees "no results" although the shop has the item.

When the strict call returns nothing we try, in order: (1) the query with filler words and
price phrases removed, (2) common spellings and joined words swapped for the usual one
("tires" -> "tyres", "tshirt" -> "t shirt"). The shopper's own words come before any swap,
and the first variant with results wins. Dropping words is deliberately NOT tried: which word
is the item depends on the phrase ("gaming laptop", "charger for iphone"), and a wrong guess
shows unrelated goods. Strict matches are never replaced: this runs only on an empty
result.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable

from app.services.search.relevance import tokenize

# A price phrase: a word like "under" plus an amount of 3+ digits (spaces or commas inside are
# allowed), or a currency mark plus an amount. Model names and sizes look like prices
# ("air max 270", "logitech k380", "budget 32 inch tv", "5 kw 48 volt"), so small numbers, a
# number followed by a unit, "max"/"over"/"around" without a currency mark, and a bare "k380"
# are never read as prices.
_AMOUNT = r"\d{1,3}(?:[ ,]\d{3})+|\d{3,}"
_UNITS = (
    "inch|inches|in|litres?|liters?|l|kg|g|gb|tb|mb|w|kw|watts?|v|volts?|plates?|burners?"
    "|ml|cm|mm|m"
)
_NOT_A_UNIT = rf"(?!\s*(?:{_UNITS})\b)"
_PRICE_PHRASE_RE = re.compile(
    rf"\b(?:under|below|above|less than|more than|upto|up to)\s*(?:k|zmw|kw)?\s*"
    rf"(?:{_AMOUNT}){_NOT_A_UNIT}"
    rf"|\b(?:over|around|max|min)\s*(?:k|zmw|kw)\s*\d[\d,]*\b"
    rf"|(?<!\d)(?<!\d\s)\b(?:zmw|kw)\s*\d[\d,]*\b"
    rf"|\bk\s*\d{{1,3}}(?:,\d{{3}})+\b",
    re.IGNORECASE,
)
# Phrases about the shopper, not the item. "a", "i" and "can" are product words too
# ("vitamin a", "jerry can"), so they are only removed inside these phrases.
_PHRASE_RE = re.compile(
    r"\b(?:where can i|can i|do you sell|i am looking for|i'm looking for|i need|i want"
    r"|looking for)\b(?:\s+(?:a|an)\b)?",
    re.IGNORECASE,
)
_ARTICLE_RE = re.compile(r"\b(buy|get|find|need|want|sell|selling|for)\s+(?:a|an)\b", re.IGNORECASE)
logger = logging.getLogger(__name__)

MAX_VARIANTS = 4

# Words that describe the shopper's intent, not the item. Place names are here because
# product titles do not carry them ("cement in lusaka").
FILLER_WORDS = frozenset(
    {
        "the", "of", "for", "in", "at", "on", "to", "from", "with", "and", "or",
        "me", "my", "we", "you", "is", "are", "do", "does", "where", "what",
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
    cleaned = _ARTICLE_RE.sub(r"\1", _PHRASE_RE.sub(" ", query.lower()))
    cleaned = _PRICE_PHRASE_RE.sub(" ", cleaned)
    tokens = [t for t in tokenize(cleaned) if t not in FILLER_WORDS]
    variants: list[str] = []

    def add(parts: list[str]) -> None:
        candidate = " ".join(parts)
        if parts and candidate != original and candidate not in variants:
            variants.append(candidate)

    substituted = [COMPOUND_SPLITS.get(t) or EQUIVALENT_WORDS.get(t) or t for t in tokens]
    add(tokens)
    add(substituted)
    return variants[:MAX_VARIANTS]


def retry_relaxed[T](query: str, search: Callable[[str], list[T]]) -> list[T]:
    """Results of the first fallback query that finds anything; ``[]`` when none does.

    A failing fallback call is logged and ends the retry: the strict search already succeeded with
    no results, so an error here must never turn that empty answer into a failure.
    """
    for variant in relaxed_queries(query):
        try:
            found = search(variant)
        except Exception:
            # Stop at the first failure: a stalled database must not cost four more waits.
            logger.warning("relaxed search variant failed", exc_info=True)
            return []
        if found:
            return found
    return []
