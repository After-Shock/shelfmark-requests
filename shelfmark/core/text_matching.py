"""Shared book title and author normalization / fuzzy matching utilities."""

from __future__ import annotations

import difflib
import re
from typing import Any

_TITLE_RATIO = 0.92
_TITLE_STOP_WORDS = {"a", "an", "and", "of", "the"}
_BENIGN_SUFFIX_TOKENS = {
    "adaptation",
    "audio",
    "audiobook",
    "book",
    "dramatized",
    "dramatised",
    "edition",
    "enhanced",
    "novel",
    "unabridged",
}


def normalize_text(s: str) -> str:
    """Lowercase and strip punctuation for fuzzy comparison."""
    return re.sub(r"[^\w\s]", "", s.lower()).strip()


def title_tokens(s: str) -> list[str]:
    """Split a title into normalized tokens, dropping common filler words."""
    return [token for token in normalize_text(s).split() if token and token not in _TITLE_STOP_WORDS]


def is_boundary_prefix_match(query_title: str, item_title: str) -> bool:
    """Return True when the item only adds benign suffix tokens to the query title."""
    norm_query = normalize_text(query_title)
    norm_item = normalize_text(item_title)
    if not norm_query or not norm_item:
        return False
    if norm_query == norm_item:
        return True
    if not norm_item.startswith(f"{norm_query} "):
        return False

    suffix_tokens = [
        token
        for token in norm_item[len(norm_query):].strip().split()
        if token and token not in _TITLE_STOP_WORDS
    ]
    return bool(suffix_tokens) and set(suffix_tokens) <= _BENIGN_SUFFIX_TOKENS


def titles_match(query_title: str, item_title: str) -> bool:
    """Return True when two titles are close enough to represent the same work."""
    norm_query = normalize_text(query_title)
    norm_item = normalize_text(item_title)
    if not norm_query or not norm_item:
        return False

    if is_boundary_prefix_match(query_title, item_title):
        return True

    query_tokens = set(title_tokens(query_title))
    item_tokens = set(title_tokens(item_title))
    if query_tokens and item_tokens and query_tokens == item_tokens:
        return True

    # Allow small typos only when the titles have the same token structure.
    if len(norm_query.split()) == len(norm_item.split()):
        return difflib.SequenceMatcher(None, norm_query, norm_item).ratio() >= _TITLE_RATIO

    return False


class TitleIndex:
    """Shortlist library positions for titles_match, preserving order and duplicates.

    Index every searchable variant of a row at the same position. Callers still
    validate candidates with the original matcher, including variant and author rules.
    """

    def __init__(self) -> None:
        self._tokens: dict[frozenset[str], list[int]] = {}
        self._lengths: dict[int, dict[int, list[tuple[int, str]]]] = {}

    @staticmethod
    def _key(words: list[str]) -> frozenset[str]:
        # Both reordered tokens and benign suffixes preserve this key.
        return frozenset(words).difference(_TITLE_STOP_WORDS, _BENIGN_SUFFIX_TOKENS)

    def add(self, position: int, title: str) -> None:
        normalized = normalize_text(title)
        if not normalized:
            return
        words = normalized.split()
        self._tokens.setdefault(self._key(words), []).append(position)
        lengths = self._lengths.setdefault(len(words), {})
        lengths.setdefault(len(normalized), []).append((position, normalized))

    def candidates(self, *titles: str) -> list[int]:
        positions: set[int] = set()
        for title in titles:
            normalized = normalize_text(title)
            if not normalized:
                continue
            words = normalized.split()
            positions.update(self._tokens.get(self._key(words), ()))

            # Only titles with the same word count can pass the typo rule.
            # quick_ratio bounds ratio from above using character counts. Put
            # the query second to reuse those counts across the entire bucket.
            matcher = difflib.SequenceMatcher(None, "", normalized)
            n = len(normalized)
            for length, entries in self._lengths.get(len(words), {}).items():
                if 2 * min(n, length) / (n + length) < _TITLE_RATIO:
                    continue
                for position, item in entries:
                    matcher.set_seq1(item)
                    if matcher.quick_ratio() >= _TITLE_RATIO:
                        positions.add(position)
        return sorted(positions)


def titles_without_series(item_title: str, series: str) -> list[str]:
    """Return the title plus the title with any leading series name stripped."""
    titles = [item_title]
    norm_title = normalize_text(item_title)
    for name in series.split(","):
        name = normalize_text(re.sub(r"\s*#\s*[\d.]+\s*$", "", name))
        match = name and re.match(rf"{re.escape(name)}\s+(?:and|in)\s+(.+)", norm_title)
        if match:
            titles.append(match.group(1))
    return titles


def authors_match(query_author: str, item_authors: str, threshold: float = 0.70) -> bool:
    """Return True when query_author fuzzy-matches any name in item_authors (or either is empty)."""
    norm_author = normalize_text(query_author or "")
    names = [normalize_text(a) for a in re.split(r"[/,;&]", item_authors or "") if a.strip()]
    if not norm_author or not names:
        return True
    return any(difflib.SequenceMatcher(None, norm_author, name).ratio() >= threshold for name in names)


def item_matches(title: str, author: str, item: dict[str, Any]) -> bool:
    """Return True when a library item ({'title','author','series'}) matches title and author."""
    if not any(
        titles_match(title, t)
        for t in titles_without_series(item.get("title", ""), item.get("series", ""))
    ):
        return False
    return authors_match(author, item.get("author", "") or "")


# Backwards-compatible aliases
_normalize = normalize_text
_title_tokens = title_tokens
_is_boundary_prefix_match = is_boundary_prefix_match
_titles_match = titles_match
_titles_without_series = titles_without_series
