"""Post-retrieval relevance guard for ``search_rrf`` hits.

``search_rrf`` fuses an FTS lane, a trigram lane and a vector lane. The vector lane
has no distance cutoff: it ranks the nearest 100 documents for *any* query, so a
short query such as ``t-shirt`` or ``phone`` pulls in unrelated documents (event
ticket tiers, vendor profiles) purely because they are the "least far" vectors. A
short query carries too little context for the semantic lane to be trusted on its
own, so for it a hit must also be a lexical (or near-typo) match.

The guard is deliberately conservative for long, natural-language queries (the
semantic lane is genuinely useful there) and for hits that already match lexically.
It also hides catalogue products that have no active vendor offer: the product
search document carries ``price_min_ngwee = NULL`` exactly when no active listing
from an active vendor exists, and such a product's page is a dead end.
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.services.search import SearchHit

# Queries with at most this many significant tokens are "short": lexical match required.
SHORT_QUERY_MAX_TOKENS = 3
# Tokens shorter than this are noise ("a", "of", "to") and never count as evidence.
MIN_TOKEN_LENGTH = 2
# Typo tolerance for a query token against a document word (chitange ~ chitenge).
FUZZY_TOKEN_RATIO = 0.8
# Fuzzy comparison is only meaningful for tokens long enough to carry a typo.
MIN_FUZZY_TOKEN_LENGTH = 4

# Words that describe the shopper's intent, not the item. Place names are here because
# product titles do not carry them ("cement in lusaka"). Never evidence of a match.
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
# Ranking by word coverage is for short phrases: longer questions keep their fused (semantic)
# order. Bounded CPU: few query words, few synonym words, first hits, first words of a hit.
COVERAGE_MAX_TOKENS = 4
COVERAGE_MAX_EXTRA_TOKENS = 4
COVERAGE_MAX_HITS = 100
MAX_HIT_WORDS = 60

_WORD_RE = re.compile(r"[a-z0-9]+", re.IGNORECASE)
# Longest-first so "plumbers" -> "plumb" rather than "plumber".
_SUFFIXES = ("ing", "ers", "er", "es", "s")
MIN_STEM_LENGTH = 3


def tokenize(text: str) -> list[str]:
    """Lower-cased alphanumeric tokens (``t-shirt`` -> ``t``, ``shirt``)."""
    return [token for token in _WORD_RE.findall(text.lower()) if token]


def significant_tokens(*queries: str) -> list[str]:
    seen: dict[str, None] = {}
    for query in queries:
        for token in tokenize(query):
            if len(token) >= MIN_TOKEN_LENGTH:
                seen.setdefault(token, None)
    return list(seen)


def stem(token: str) -> str:
    """Crude plural / agent-noun stem so "phones" and "plumber" match "phone"/"plumbing"."""
    for suffix in _SUFFIXES:
        if token.endswith(suffix) and len(token) - len(suffix) >= MIN_STEM_LENGTH:
            return token[: -len(suffix)]
    return token


def is_short_query(query: str) -> bool:
    tokens = significant_tokens(query)
    return 0 < len(tokens) <= SHORT_QUERY_MAX_TOKENS


def _common_prefix_length(a: str, b: str) -> int:
    count = 0
    for left, right in zip(a, b, strict=False):
        if left != right:
            break
        count += 1
    return count


def _is_near_word(token: str, word: str) -> bool:
    """Typo-tolerant word match: similar spelling, or a long shared start ("charga"/"charger")."""
    if abs(len(word) - len(token)) > 2:
        return False
    if SequenceMatcher(None, token, word).ratio() >= FUZZY_TOKEN_RATIO:
        return True
    return _common_prefix_length(token, word) >= max(MIN_FUZZY_TOKEN_LENGTH + 1, len(token) - 1)


def _hit_text(hit: SearchHit) -> str:
    parts = [hit.title, hit.body or "", hit.category_path or ""]
    parts.extend(hit.locale_terms or [])
    return " ".join(parts).lower()


def _token_in_hit(token: str, haystack: str, compact: str, words: set[str]) -> bool:
    base = stem(token)
    if token in haystack or token in compact or base in haystack:
        return True
    return len(token) >= MIN_FUZZY_TOKEN_LENGTH and any(_is_near_word(token, w) for w in words)


def _hit_index(hit: SearchHit) -> tuple[str, str, set[str]]:
    haystack = _hit_text(hit)
    # Compact form so "t-shirt" matches "tshirt" and "T Shirt" ("tshirt" vs "t shirt").
    return haystack, re.sub(r"[^a-z0-9]", "", haystack), set(tokenize(haystack))


def hit_matches_lexically(hit: SearchHit, tokens: list[str]) -> bool:
    """True when any query token appears in, or is a near-typo of, the hit's text."""
    if not tokens:
        return True
    haystack, compact, words = _hit_index(hit)
    return any(_token_in_hit(token, haystack, compact, words) for token in tokens)


def _plain(word: str) -> str:
    """Singular-ish form so "tv"/"tvs" and "shoe"/"shoes" compare equal."""
    return word[:-1] if len(word) >= 3 and word.endswith("s") and not word.endswith("ss") else word


def _coverage_match(token: str, compact: str, words: set[str]) -> bool:
    """Whole-word match (plural tolerant) or near-typo; never a match inside another word."""
    if any(ch.isdigit() for ch in token):
        return token in compact  # "5kg" == "5 kg"
    plain = _plain(token)
    if plain in words:
        return True
    return len(token) >= MIN_FUZZY_TOKEN_LENGTH + 1 and any(
        abs(len(w) - len(token)) <= 1 and _is_near_word(token, w) for w in words
    )


def _coverage_text(hit: SearchHit) -> tuple[str, set[str]]:
    """Compact text and plain word set for ranking: title, category and aliases in full,
    only the first words of the (possibly long) description."""
    body_words = tokenize(hit.body or "")[:MAX_HIT_WORDS]
    head = " ".join([hit.title, hit.category_path or "", *(hit.locale_terms or [])]).lower()
    text = f"{head} {' '.join(body_words)}"
    return re.sub(r"[^a-z0-9]", "", text), {_plain(w) for w in tokenize(text)}


def _matched_count(tokens: list[str], compact: str, words: set[str]) -> int:
    """How many query words the hit has; "power bank" counts both for "Powerbank"."""
    matched = [_coverage_match(t, compact, words) for t in tokens]
    for i in range(len(tokens) - 1):
        if not (matched[i] and matched[i + 1]) and _plain(tokens[i] + tokens[i + 1]) in words:
            matched[i] = matched[i + 1] = True
    return sum(matched)


def rank_by_token_coverage(
    hits: list[SearchHit], *, query: str, expanded_query: str = ""
) -> list[SearchHit]:
    """Put hits that match more of the query's words first; ties keep their fused order.

    The trigram lane compares the whole query to a title, so a short title such as
    "Samsung Phone Charger" can outrank "Samsung Galaxy A15" for "samsung phone". Counting
    the query words each hit really contains (title, brand/body, category, aliases; whole
    words, plural and typo tolerant) fixes the order of multi-word searches. Filler words
    ("for", "in", "lusaka") never count, and fewer than two, or more than four, real words
    leaves the order alone.
    """
    own = significant_tokens(query)
    tokens = [t for t in own if t not in FILLER_WORDS]
    if len(tokens) < 2 or len(tokens) > COVERAGE_MAX_TOKENS or len(hits) < 2:
        return hits
    extra = [
        t for t in significant_tokens(expanded_query) if t not in own and t not in FILLER_WORDS
    ][:COVERAGE_MAX_EXTRA_TOKENS]
    window, rest = hits[:COVERAGE_MAX_HITS], hits[COVERAGE_MAX_HITS:]
    scored: list[tuple[int, int, SearchHit]] = []
    for position, hit in enumerate(window):
        compact, words = _coverage_text(hit)
        matched = _matched_count(tokens, compact, words)
        # A synonym/alias expansion counts once, so "foni" == "phone" is not a bonus word.
        if matched < len(tokens) and any(_coverage_match(t, compact, words) for t in extra):
            matched += 1
        scored.append((-matched, position, hit))
    scored.sort(key=lambda item: (item[0], item[1]))
    return [hit for _m, _p, hit in scored] + rest


def has_active_offer(hit: SearchHit) -> bool:
    """Whether a hit is worth showing from the "is anything buyable?" angle.

    Only canonical *product* documents can be offer-less; services, events, vendors
    and per-listing documents are never dropped by this check.
    """
    if hit.entity_kind != "product":
        return True
    return hit.price_min_ngwee is not None


def apply_relevance_guard(
    hits: list[SearchHit],
    *,
    query: str,
    expanded_query: str = "",
) -> list[SearchHit]:
    """Drop offer-less catalogue products and, for short queries, non-lexical hits.

    ``query`` and ``expanded_query`` (synonym expansion, e.g. Bemba/Nyanja aliases)
    both contribute tokens, so a hit matching only through an alias still survives.
    """
    if not hits:
        return hits

    kept = [hit for hit in hits if has_active_offer(hit)]
    if not query.strip() or not is_short_query(query):
        return kept

    tokens = significant_tokens(query, expanded_query)
    return [hit for hit in kept if hit_matches_lexically(hit, tokens)]
