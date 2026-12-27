"""Is an ebook already in the Calibre library? Reads Calibre's metadata.db read-only."""

from __future__ import annotations

import os
import sqlite3
import threading
from typing import Any, Optional

from shelfmark.core.text_matching import TitleIndex, authors_match, titles_match

_DEFAULT_DB_PATH = "/calibre-library/metadata.db"
_cache_lock = threading.Lock()
_Library = tuple[list[tuple[Any, str, str]], TitleIndex]
_rows_cache: tuple[str, float, _Library] | None = None


def _main_title(title: str) -> str:
    """Title without its subtitle ("Daggermouth: A Dark Dystopian Romance" -> "Daggermouth")."""
    return title.split(":", 1)[0]


def _load_rows(path: str) -> _Library:
    """Return cached (id, title, authors) rows and title index, refreshing whenever metadata.db mtime changes."""
    global _rows_cache
    mtime = os.path.getmtime(path)
    with _cache_lock:
        if _rows_cache is not None and _rows_cache[0] == path and _rows_cache[1] == mtime:
            return _rows_cache[2]

    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
    try:
        rows = conn.execute(
            "SELECT b.id, b.title, group_concat(a.name, '&') FROM books b "
            "LEFT JOIN books_authors_link l ON l.book = b.id "
            "LEFT JOIN authors a ON a.id = l.author GROUP BY b.id"
        ).fetchall()
    finally:
        conn.close()

    index = TitleIndex()
    for position, (_, title, _) in enumerate(rows):
        index.add(position, title or "")
        if title and ":" in title:
            index.add(position, _main_title(title))

    library = (rows, index)
    with _cache_lock:
        _rows_cache = (path, mtime, library)
    return library


def find_match(title: str, author: str) -> Optional[dict[str, Any]]:
    """First of find_matches, or None."""
    return next(iter(find_matches(title, author, limit=1)), None)


def find_matches(title: str, author: str, limit: int = 5) -> list[dict[str, Any]]:
    """Return up to `limit` library books matching title (and author, when given).

    Empty list when the library isn't mounted. Errors reading it propagate; callers fail open.
    """
    path = os.getenv("CALIBRE_LIBRARY_DB_PATH", _DEFAULT_DB_PATH)
    if not os.path.isfile(path):
        return []
    rows, index = _load_rows(path)

    found: list[dict[str, Any]] = []
    variants = (title, _main_title(title)) if ":" in title else (title,)
    for position in index.candidates(*variants):
        book_id, item_title, item_authors = rows[position]
        if not (
            titles_match(title, item_title or "")
            or titles_match(_main_title(title), _main_title(item_title or ""))
        ):
            continue
        if authors_match(author, item_authors or ""):
            found.append({
                "id": book_id,
                "title": item_title,
                "author": " & ".join(n.strip() for n in (item_authors or "").split("&")),
            })
            if len(found) >= limit:
                break
    return found


def get_book(book_id: int) -> Optional[dict[str, Any]]:
    """The library book with this id as {'id','title','author'}, or None."""
    path = os.getenv("CALIBRE_LIBRARY_DB_PATH", _DEFAULT_DB_PATH)
    if not os.path.isfile(path):
        return None
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
    try:
        row = conn.execute(
            "SELECT b.id, b.title, group_concat(a.name, '&') FROM books b "
            "LEFT JOIN books_authors_link l ON l.book = b.id "
            "LEFT JOIN authors a ON a.id = l.author WHERE b.id = ? GROUP BY b.id",
            (book_id,),
        ).fetchone()
    finally:
        conn.close()
    if not row:
        return None
    return {"id": row[0], "title": row[1] or "",
            "author": " & ".join(n.strip() for n in (row[2] or "").split("&"))}
