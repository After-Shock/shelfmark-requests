"""SQLite request database for book/audiobook request workflow."""

import re
import sqlite3
import threading
import unicodedata
from typing import Any, Dict, List, Literal, Optional

from shelfmark.core.logger import setup_logger

logger = setup_logger(__name__)


_ADMIN_ACTIVE_VISIBILITY = (
    "((r.hidden_from_admin = 0 OR r.hidden_from_admin IS NULL) "
    "OR r.status NOT IN ('fulfilled','denied','failed','cancelled'))"
)


def _user_request_visibility(user_id: int, include_shared_prereleases: bool) -> tuple[str, list]:
    """Own rows plus one shared pre-release per group, using the viewer's row if tracked."""
    if not include_shared_prereleases:
        return "r.user_id = ?", [user_id]
    return """(r.user_id = ? OR (
        r.status = 'prerelease_requested' AND r.canonical_request_id IS NULL
        AND NOT EXISTS (
            SELECT 1 FROM requests own
            WHERE own.user_id = ? AND own.canonical_request_id = r.id
              AND own.status = 'prerelease_requested'
        )
    ))""", [user_id, user_id]


def _sanitize_url(url: Optional[str]) -> Optional[str]:
    """Return url only if it uses http:// or https://, else None."""
    if url and (url.startswith("http://") or url.startswith("https://")):
        return url
    return None


def _normalize_match_text(value: Optional[str]) -> str:
    """Normalize human-readable fields before matching requests."""
    normalized = unicodedata.normalize("NFKC", value or "")
    return " ".join(normalized.strip().casefold().split())


def _same_request_identity(
    existing: Dict[str, Any], *, title: str, author: Optional[str],
    content_type: str, provider: Optional[str], provider_id: Optional[str],
    prefer_alternate_version: Any = False,
) -> bool:
    """Return whether an active canonical request represents the same item."""
    if existing["content_type"] != content_type:
        return False
    if bool(existing.get("prefer_alternate_version")) != bool(prefer_alternate_version):
        return False
    if (
        provider and provider_id and existing.get("provider") and existing.get("provider_id")
        and _normalize_match_text(existing["provider"]) == _normalize_match_text(provider)
    ):
        return existing["provider_id"].strip() == provider_id.strip()
    # No shared provider (e.g. a Google Books pre-release request, then Hardcover on
    # release day): match on title and author.
    return (
        _normalize_match_text(existing.get("title")) == _normalize_match_text(title)
        and _author_key(existing.get("author")) == _author_key(author)
    )


def _author_key(value: Optional[str]) -> tuple[str, ...]:
    """Author names without punctuation or initials, so "Sarah J. Maas" == "Sarah Maas"."""
    words = re.findall(r"\w+", _normalize_match_text(value))
    return tuple(sorted(w for w in words if len(w) > 1))


class RequestGroupIntegrityError(RuntimeError):
    """Raised when linked requests do not form a valid one-level group."""


def _canonical_id_for_row(conn: sqlite3.Connection, request_id: int) -> Optional[int]:
    """Return a validated canonical ID, or None when the request does not exist."""
    row = conn.execute(
        "SELECT id, canonical_request_id FROM requests WHERE id = ?", (request_id,)
    ).fetchone()
    if not row:
        return None
    canonical_id = row["canonical_request_id"]
    if canonical_id is None:
        return row["id"]
    if canonical_id == row["id"]:
        reason = "self-referential canonical request link"
    else:
        canonical = conn.execute(
            "SELECT id, canonical_request_id FROM requests WHERE id = ?", (canonical_id,)
        ).fetchone()
        if not canonical:
            reason = "dangling canonical request link"
        elif canonical["canonical_request_id"] is not None:
            if canonical["canonical_request_id"] == row["id"]:
                reason = "cyclic canonical request link"
            else:
                reason = "canonical request points to another linked request"
        else:
            return canonical["id"]
    message = f"Request group integrity error for request {request_id}: {reason}"
    logger.error(message)
    raise RequestGroupIntegrityError(message)


def _validate_group_descendants(conn: sqlite3.Connection, canonical_id: int) -> None:
    """Reject malformed links anywhere beneath a canonical group member."""
    rows = conn.execute(
        """WITH RECURSIVE descendants(id) AS (
               SELECT id FROM requests WHERE canonical_request_id = ?
               UNION
               SELECT r.id FROM requests r
               JOIN descendants d ON r.canonical_request_id = d.id
           )
           SELECT id FROM descendants""",
        (canonical_id,),
    ).fetchall()
    for row in rows:
        _canonical_id_for_row(conn, row["id"])


_VALID_STATUSES = (
    "pending",
    "approved",
    "denied",
    "downloading",
    "fulfilled",
    "failed",
    "cancelled",
    "prerelease_requested",
    "no_sources_requested",
)
_VALID_CONTENT_TYPES = ("ebook", "audiobook")
_TERMINAL_STATUSES = {"fulfilled", "denied", "failed", "cancelled"}
_ACTIVE_GROUP_STATUSES = {
    "pending", "prerelease_requested", "approved", "downloading", "no_sources_requested",
}
CreateRequestOutcome = Literal["created", "joined", "already_joined"]

_CREATE_REQUESTS_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS requests (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id         INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    canonical_request_id INTEGER REFERENCES requests(id) ON DELETE SET NULL,
    status          TEXT NOT NULL DEFAULT 'pending'
                    CHECK(status IN ('pending','approved','denied','downloading','fulfilled','failed','cancelled','prerelease_requested','no_sources_requested')),
    content_type    TEXT NOT NULL DEFAULT 'ebook' CHECK(content_type IN ('ebook','audiobook')),
    title           TEXT NOT NULL,
    author          TEXT,
    year            TEXT,
    cover_url       TEXT,
    description     TEXT,
    isbn_10         TEXT,
    isbn_13         TEXT,
    provider        TEXT,
    provider_id     TEXT,
    series_name     TEXT,
    series_position REAL,
    admin_note      TEXT,
    approved_by     INTEGER REFERENCES users(id) ON DELETE SET NULL,
    download_task_id TEXT,
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    prefer_alternate_version INTEGER DEFAULT 0,
    completed_at    TIMESTAMP DEFAULT NULL
);
"""

_CREATE_QUOTA_USAGE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS request_quota_usage (
    request_id  INTEGER PRIMARY KEY,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
)
"""

_CREATE_REPORT_TABLES_SQL = """
CREATE TABLE IF NOT EXISTS request_deliveries (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    request_id       INTEGER REFERENCES requests(id) ON DELETE SET NULL,
    report_id        INTEGER,
    source           TEXT,
    release_id       TEXT,
    release_title    TEXT,
    format           TEXT,
    final_path       TEXT,
    library          TEXT CHECK (library IN ('abs', 'calibre')),
    library_item_id  TEXT,
    item_key         TEXT,
    delivered_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_request_deliveries_item_key ON request_deliveries(item_key);
CREATE TABLE IF NOT EXISTS media_reports (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    item_key         TEXT NOT NULL,
    library          TEXT,
    library_item_id  TEXT,
    content_type     TEXT,
    title            TEXT,
    author           TEXT,
    provider         TEXT,
    provider_id      TEXT,
    request_id       INTEGER,
    problem_type     TEXT CHECK (problem_type IN (
        'wrong_language', 'wrong_edition', 'broken_file', 'audio_problem',
        'wrong_cover', 'wrong_details', 'other')),
    note             TEXT,
    status           TEXT CHECK (status IN (
        'open', 'fixing', 'awaiting_approval', 'needs_action', 'fixed', 'dismissed')),
    auto_attempted   INTEGER DEFAULT 0,
    created_by       INTEGER REFERENCES users(id) ON DELETE SET NULL,
    task_id          TEXT,
    undo_json        TEXT,
    resolution_note  TEXT,
    created_at       TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at       TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_media_reports_one_open
    ON media_reports(item_key)
    WHERE status IN ('open', 'fixing', 'awaiting_approval', 'needs_action');
CREATE TABLE IF NOT EXISTS media_report_users (
    report_id INTEGER NOT NULL REFERENCES media_reports(id) ON DELETE CASCADE,
    user_id   INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    PRIMARY KEY (report_id, user_id)
);
CREATE TABLE IF NOT EXISTS report_quota_usage (
    report_id  INTEGER PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
"""


class RequestLimitReached(Exception):
    """The user has no weekly requests left and the request would be a new one."""


class RequestDB:
    """Thread-safe SQLite request database (shares users.db)."""

    def __init__(self, db_path: str):
        self._db_path = db_path
        self._lock = threading.Lock()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path, timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def initialize(self) -> None:
        """Create requests table if it doesn't exist, then run migrations."""
        with self._lock:
            conn = self._connect()
            try:
                conn.executescript(_CREATE_REQUESTS_TABLE_SQL)
                self._run_migrations(conn)
                conn.commit()
            finally:
                conn.close()
        logger.info("Request database initialized")

    def _run_migrations(self, conn: sqlite3.Connection) -> None:
        """Run numbered schema migrations."""
        # Ensure schema_version table exists
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL)"
        )
        row = conn.execute("SELECT version FROM schema_version").fetchone()
        current_version = row["version"] if row else 0
        if not row:
            conn.execute("INSERT INTO schema_version (version) VALUES (0)")

        if current_version < 1:
            # Migration 1: add hidden_from_admin column
            cursor = conn.execute("PRAGMA table_info(requests)")
            columns = [r[1] for r in cursor.fetchall()]
            if "hidden_from_admin" not in columns:
                logger.info("Migration 1: Adding hidden_from_admin column")
                conn.execute(
                    "ALTER TABLE requests ADD COLUMN hidden_from_admin INTEGER DEFAULT 0"
                )
            conn.execute("UPDATE schema_version SET version = 1")

        if current_version < 2:
            # Migration 2: add 'cancelled' to CHECK constraint
            # SQLite can't ALTER CHECK constraints, so recreate the table
            table_sql = conn.execute(
                "SELECT sql FROM sqlite_master WHERE type='table' AND name='requests'"
            ).fetchone()
            if table_sql and "'cancelled'" not in table_sql["sql"]:
                logger.info("Migration 2: Adding 'cancelled' to status CHECK constraint")
                conn.executescript("""
                    CREATE TABLE IF NOT EXISTS requests_new (
                        id              INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id         INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                        status          TEXT NOT NULL DEFAULT 'pending'
                        CHECK(status IN ('pending','approved','denied','downloading','fulfilled','failed','cancelled','prerelease_requested')),
                        content_type    TEXT NOT NULL DEFAULT 'ebook' CHECK(content_type IN ('ebook','audiobook')),
                        title           TEXT NOT NULL,
                        author          TEXT,
                        year            TEXT,
                        cover_url       TEXT,
                        description     TEXT,
                        isbn_10         TEXT,
                        isbn_13         TEXT,
                        provider        TEXT,
                        provider_id     TEXT,
                        series_name     TEXT,
                        series_position REAL,
                        admin_note      TEXT,
                        approved_by     INTEGER REFERENCES users(id) ON DELETE SET NULL,
                        download_task_id TEXT,
                        created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        updated_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        hidden_from_admin INTEGER DEFAULT 0
                    );
                    INSERT INTO requests_new SELECT
                        id, user_id, status, content_type, title, author, year,
                        cover_url, description, isbn_10, isbn_13, provider, provider_id,
                        series_name, series_position, admin_note, approved_by,
                        download_task_id, created_at, updated_at, hidden_from_admin
                    FROM requests;
                    DROP TABLE requests;
                    ALTER TABLE requests_new RENAME TO requests;
                """)
            conn.execute("UPDATE schema_version SET version = 2")

        if current_version < 3:
            # Migration 3: add prefer_alternate_version column
            cursor = conn.execute("PRAGMA table_info(requests)")
            columns = [r[1] for r in cursor.fetchall()]
            if "prefer_alternate_version" not in columns:
                logger.info("Migration 3: Adding prefer_alternate_version column")
                conn.execute(
                    "ALTER TABLE requests ADD COLUMN prefer_alternate_version INTEGER DEFAULT 0"
                )
            conn.execute("UPDATE schema_version SET version = 3")

        if current_version < 4:
            # Migration 4: add is_manual_request and is_released columns
            cursor = conn.execute("PRAGMA table_info(requests)")
            columns = [r[1] for r in cursor.fetchall()]
            if "is_manual_request" not in columns:
                logger.info("Migration 4: Adding is_manual_request column")
                conn.execute(
                    "ALTER TABLE requests ADD COLUMN is_manual_request INTEGER DEFAULT 0"
                )
            if "is_released" not in columns:
                logger.info("Migration 4: Adding is_released column")
                conn.execute(
                    "ALTER TABLE requests ADD COLUMN is_released INTEGER DEFAULT NULL"
                )
            conn.execute("UPDATE schema_version SET version = 4")

        if current_version < 5:
            cursor = conn.execute("PRAGMA table_info(requests)")
            columns = [r[1] for r in cursor.fetchall()]
            if "expected_release_date" not in columns:
                logger.info("Migration 5: Adding expected_release_date column")
                conn.execute(
                    "ALTER TABLE requests ADD COLUMN expected_release_date TEXT DEFAULT NULL"
                )
            conn.execute("UPDATE schema_version SET version = 5")

        if current_version < 6:
            # Migration 6: add 'prerelease_requested' to CHECK constraint
            # SQLite can't ALTER CHECK constraints, so recreate the table
            table_sql = conn.execute(
                "SELECT sql FROM sqlite_master WHERE type='table' AND name='requests'"
            ).fetchone()
            if table_sql and "'prerelease_requested'" not in table_sql["sql"]:
                logger.info(
                    "Migration 6: Adding 'prerelease_requested' to status CHECK constraint"
                )
                conn.executescript("""
                    CREATE TABLE IF NOT EXISTS requests_new (
                        id              INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id         INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                        status          TEXT NOT NULL DEFAULT 'pending'
                                        CHECK(status IN ('pending','approved','denied','downloading','fulfilled','failed','cancelled','prerelease_requested')),
                        content_type    TEXT NOT NULL DEFAULT 'ebook' CHECK(content_type IN ('ebook','audiobook')),
                        title           TEXT NOT NULL,
                        author          TEXT,
                        year            TEXT,
                        cover_url       TEXT,
                        description     TEXT,
                        isbn_10         TEXT,
                        isbn_13         TEXT,
                        provider        TEXT,
                        provider_id     TEXT,
                        series_name     TEXT,
                        series_position REAL,
                        admin_note      TEXT,
                        approved_by     INTEGER REFERENCES users(id) ON DELETE SET NULL,
                        download_task_id TEXT,
                        created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        updated_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        hidden_from_admin INTEGER DEFAULT 0,
                        prefer_alternate_version INTEGER DEFAULT 0,
                        is_manual_request INTEGER DEFAULT 0,
                        is_released INTEGER DEFAULT NULL,
                        expected_release_date TEXT DEFAULT NULL,
                        completed_at TIMESTAMP DEFAULT NULL
                    );
                    INSERT INTO requests_new SELECT
                        id, user_id, status, content_type, title, author, year,
                        cover_url, description, isbn_10, isbn_13, provider, provider_id,
                        series_name, series_position, admin_note, approved_by,
                        download_task_id, created_at, updated_at, hidden_from_admin,
                        prefer_alternate_version, is_manual_request, is_released,
                        expected_release_date, NULL
                    FROM requests;
                    DROP TABLE requests;
                    ALTER TABLE requests_new RENAME TO requests;
                """)
            conn.execute("UPDATE schema_version SET version = 6")

        if current_version < 7:
            cursor = conn.execute("PRAGMA table_info(requests)")
            columns = [r[1] for r in cursor.fetchall()]
            if "completed_at" not in columns:
                logger.info("Migration 7: Adding completed_at column")
                conn.execute(
                    "ALTER TABLE requests ADD COLUMN completed_at TIMESTAMP DEFAULT NULL"
                )
            conn.execute("UPDATE requests SET completed_at = updated_at WHERE status IN ('fulfilled','denied','failed','cancelled') AND completed_at IS NULL")
            conn.execute("UPDATE schema_version SET version = 7")

        if current_version < 8:
            table_sql = conn.execute(
                "SELECT sql FROM sqlite_master WHERE type='table' AND name='requests'"
            ).fetchone()
            if table_sql and "'no_sources_requested'" not in table_sql["sql"]:
                logger.info(
                    "Migration 8: Adding 'no_sources_requested' to status CHECK constraint"
                )
                conn.executescript("""
                    CREATE TABLE IF NOT EXISTS requests_new (
                        id              INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id         INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                        status          TEXT NOT NULL DEFAULT 'pending'
                                        CHECK(status IN ('pending','approved','denied','downloading','fulfilled','failed','cancelled','prerelease_requested','no_sources_requested')),
                        content_type    TEXT NOT NULL DEFAULT 'ebook' CHECK(content_type IN ('ebook','audiobook')),
                        title           TEXT NOT NULL,
                        author          TEXT,
                        year            TEXT,
                        cover_url       TEXT,
                        description     TEXT,
                        isbn_10         TEXT,
                        isbn_13         TEXT,
                        provider        TEXT,
                        provider_id     TEXT,
                        series_name     TEXT,
                        series_position REAL,
                        admin_note      TEXT,
                        approved_by     INTEGER REFERENCES users(id) ON DELETE SET NULL,
                        download_task_id TEXT,
                        created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        updated_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        hidden_from_admin INTEGER DEFAULT 0,
                        prefer_alternate_version INTEGER DEFAULT 0,
                        is_manual_request INTEGER DEFAULT 0,
                        is_released INTEGER DEFAULT NULL,
                        expected_release_date TEXT DEFAULT NULL,
                        completed_at TIMESTAMP DEFAULT NULL
                    );
                    INSERT INTO requests_new SELECT
                        id, user_id, status, content_type, title, author, year,
                        cover_url, description, isbn_10, isbn_13, provider, provider_id,
                        series_name, series_position, admin_note, approved_by,
                        download_task_id, created_at, updated_at, hidden_from_admin,
                        prefer_alternate_version, is_manual_request, is_released,
                        expected_release_date, completed_at
                    FROM requests;
                    DROP TABLE requests;
                    ALTER TABLE requests_new RENAME TO requests;
                """)
            conn.execute("UPDATE schema_version SET version = 8")

        if current_version < 9:
            columns = {row[1] for row in conn.execute("PRAGMA table_info(requests)")}
            if "canonical_request_id" not in columns:
                conn.execute(
                    "ALTER TABLE requests ADD COLUMN canonical_request_id "
                    "INTEGER REFERENCES requests(id) ON DELETE SET NULL"
                )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_requests_canonical_request_id "
                "ON requests(canonical_request_id)"
            )
            conn.execute("UPDATE schema_version SET version = 9")

        if current_version < 10:
            # Title of a series pack an admin can choose to grab when the book has no release of its own.
            columns = {row[1] for row in conn.execute("PRAGMA table_info(requests)")}
            if "series_pack_offer" not in columns:
                conn.execute("ALTER TABLE requests ADD COLUMN series_pack_offer TEXT DEFAULT NULL")
            conn.execute("UPDATE schema_version SET version = 10")

        if current_version < 11:
            # Weekly request limit ledger. Kept apart from requests so deleting a
            # request doesn't give its slot back; backfilled so this week counts.
            conn.execute(_CREATE_QUOTA_USAGE_TABLE_SQL)
            conn.execute(
                "INSERT OR IGNORE INTO request_quota_usage (request_id, user_id, created_at) "
                "SELECT id, user_id, created_at FROM requests "
                "WHERE canonical_request_id IS NULL AND status != 'denied' "
                "AND user_id IN (SELECT id FROM users)"
            )
            conn.execute("UPDATE schema_version SET version = 11")

        if current_version < 12:
            # Media issue reports plus a record of what Shelfmark delivered, so a
            # reported item can be traced back to its release.
            from shelfmark.core.report_db import item_key

            conn.executescript(_CREATE_REPORT_TABLES_SQL)
            rows = conn.execute(
                "SELECT id, download_task_id, title, author, content_type FROM requests "
                "WHERE canonical_request_id IS NULL AND status = 'fulfilled' "
                "AND download_task_id IS NOT NULL AND download_task_id != ''"
            ).fetchall()
            for row in rows:
                library = "abs" if row["content_type"] == "audiobook" else "calibre"
                conn.execute(
                    "INSERT INTO request_deliveries (request_id, release_id, library, item_key) "
                    "VALUES (?, ?, ?, ?)",
                    (row["id"], row["download_task_id"], library,
                     item_key(library, row["content_type"], row["title"] or "", row["author"] or "")),
                )
            conn.execute("UPDATE schema_version SET version = 12")

    def _insert_request(
        self,
        conn: sqlite3.Connection,
        *,
        user_id: int,
        title: str,
        content_type: str = "ebook",
        author: Optional[str] = None,
        year: Optional[str] = None,
        cover_url: Optional[str] = None,
        description: Optional[str] = None,
        isbn_10: Optional[str] = None,
        isbn_13: Optional[str] = None,
        provider: Optional[str] = None,
        provider_id: Optional[str] = None,
        series_name: Optional[str] = None,
        series_position: Optional[float] = None,
        prefer_alternate_version: bool = False,
        is_manual_request: bool = False,
        is_released: Optional[bool] = None,
        expected_release_date: Optional[str] = None,
        canonical_request_id: Optional[int] = None,
        status: str = "pending",
        admin_note: Optional[str] = None,
        approved_by: Optional[int] = None,
        download_task_id: Optional[str] = None,
        series_pack_offer: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Insert and return a request using an existing transaction."""
        cursor = conn.execute(
            """INSERT INTO requests
               (user_id, title, content_type, author, year, cover_url, description,
                isbn_10, isbn_13, provider, provider_id, series_name, series_position,
                prefer_alternate_version, is_manual_request, is_released, expected_release_date,
                canonical_request_id, status, admin_note, approved_by, download_task_id,
                series_pack_offer)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (user_id, title, content_type, author, year, _sanitize_url(cover_url), description,
             isbn_10, isbn_13, provider, provider_id, series_name, series_position,
             1 if prefer_alternate_version else 0,
             1 if is_manual_request else 0,
             None if is_released is None else (1 if is_released else 0), expected_release_date,
             canonical_request_id, status, admin_note, approved_by, download_task_id,
             series_pack_offer),
        )
        return self._get_request(conn, cursor.lastrowid)

    def create_request(
        self,
        user_id: int,
        title: str,
        content_type: str = "ebook",
        author: Optional[str] = None,
        year: Optional[str] = None,
        cover_url: Optional[str] = None,
        description: Optional[str] = None,
        isbn_10: Optional[str] = None,
        isbn_13: Optional[str] = None,
        provider: Optional[str] = None,
        provider_id: Optional[str] = None,
        series_name: Optional[str] = None,
        series_position: Optional[float] = None,
        prefer_alternate_version: bool = False,
        is_manual_request: bool = False,
        is_released: Optional[bool] = None,
        canonical_request_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Create a new request. Returns the created request dict."""
        if content_type not in _VALID_CONTENT_TYPES:
            raise ValueError(f"Invalid content_type: {content_type}")
        with self._lock:
            conn = self._connect()
            try:
                if canonical_request_id is not None:
                    canonical_row = conn.execute(
                        """WITH RECURSIVE request_group(id, canonical_request_id) AS (
                               SELECT id, canonical_request_id FROM requests WHERE id = ?
                               UNION ALL
                               SELECT r.id, r.canonical_request_id
                               FROM requests r
                               JOIN request_group g ON r.id = g.canonical_request_id
                           )
                           SELECT id FROM request_group
                           WHERE canonical_request_id IS NULL""",
                        (canonical_request_id,),
                    ).fetchone()
                    if canonical_row:
                        canonical_request_id = canonical_row["id"]
                request = self._insert_request(
                    conn, user_id=user_id, title=title, content_type=content_type,
                    author=author, year=year, cover_url=cover_url, description=description,
                    isbn_10=isbn_10, isbn_13=isbn_13, provider=provider,
                    provider_id=provider_id, series_name=series_name,
                    series_position=series_position,
                    prefer_alternate_version=prefer_alternate_version,
                    is_manual_request=is_manual_request, is_released=is_released,
                    canonical_request_id=canonical_request_id,
                )
                conn.commit()
                return request
            finally:
                conn.close()

    def create_or_join_request(
        self,
        *,
        user_id: int,
        title: str,
        content_type: str = "ebook",
        author: Optional[str] = None,
        quota_limit: Optional[int] = None,
        quota_since: Optional[str] = None,
        **metadata: Any,
    ) -> tuple[Dict[str, Any], CreateRequestOutcome]:
        """Atomically create an active request or join its canonical group.

        With quota_limit, a brand-new request uses one weekly slot (counted from
        quota_since) and raises RequestLimitReached when none are left. Joining an
        existing request or getting an earlier one back is free.
        """
        if content_type not in _VALID_CONTENT_TYPES:
            raise ValueError(f"Invalid content_type: {content_type}")

        create_fields = (
            "year", "cover_url", "description", "isbn_10", "isbn_13", "provider",
            "provider_id", "series_name", "series_position", "prefer_alternate_version",
            "is_manual_request", "is_released", "expected_release_date", "status",
        )
        create_metadata = {field: metadata[field] for field in create_fields if field in metadata}
        if create_metadata.get("status", "pending") not in _VALID_STATUSES:
            raise ValueError(f"Invalid status: {create_metadata['status']}")

        with self._lock:
            conn = self._connect()
            try:
                conn.execute("BEGIN IMMEDIATE")
                candidates = conn.execute(
                    "SELECT * FROM requests WHERE canonical_request_id IS NULL "
                    "AND content_type = ? AND status IN (?,?,?,?,?) ORDER BY created_at, id",
                    (content_type, *sorted(_ACTIVE_GROUP_STATUSES)),
                ).fetchall()
                canonical = next(
                    (dict(row) for row in candidates if _same_request_identity(
                        dict(row), title=title, author=author, content_type=content_type,
                        provider=metadata.get("provider"), provider_id=metadata.get("provider_id"),
                        prefer_alternate_version=metadata.get("prefer_alternate_version"),
                    )),
                    None,
                )
                # The same user asking again for a book that failed or was denied gets
                # their earlier request back; the admin retries it from there.
                closed = None if canonical else next(
                    (dict(row) for row in conn.execute(
                        "SELECT * FROM requests WHERE user_id = ? AND content_type = ? "
                        "AND status IN ('failed', 'denied') ORDER BY id DESC",
                        (user_id, content_type),
                    ) if _same_request_identity(
                        dict(row), title=title, author=author, content_type=content_type,
                        provider=metadata.get("provider"), provider_id=metadata.get("provider_id"),
                        prefer_alternate_version=metadata.get("prefer_alternate_version"),
                    )),
                    None,
                )
                if closed:
                    result = self._get_request(conn, closed["id"])
                    outcome: CreateRequestOutcome = "already_joined"
                elif canonical is None:
                    if quota_limit is not None:
                        used = self._count_quota_usage(conn, user_id, quota_since or "")
                        if used >= quota_limit:
                            raise RequestLimitReached(
                                f"You've used all {quota_limit} of your requests this week"
                            )
                    result = self._insert_request(
                        conn, user_id=user_id, title=title, content_type=content_type,
                        author=author, **create_metadata,
                    )
                    conn.execute(
                        "INSERT OR IGNORE INTO request_quota_usage (request_id, user_id) VALUES (?, ?)",
                        (result["id"], user_id),
                    )
                    outcome = "created"
                else:
                    existing_member = conn.execute(
                        "SELECT id FROM requests WHERE user_id = ? "
                        "AND (id = ? OR canonical_request_id = ?) LIMIT 1",
                        (user_id, canonical["id"], canonical["id"]),
                    ).fetchone()
                    if existing_member:
                        result = self._get_request(conn, existing_member["id"])
                        outcome = "already_joined"
                    else:
                        result = self._insert_request(
                            conn, user_id=user_id, title=canonical["title"],
                            content_type=canonical["content_type"], author=canonical["author"],
                            year=canonical["year"], cover_url=canonical["cover_url"],
                            description=canonical["description"], isbn_10=canonical["isbn_10"],
                            isbn_13=canonical["isbn_13"], provider=canonical["provider"],
                            provider_id=canonical["provider_id"], series_name=canonical["series_name"],
                            series_position=canonical["series_position"],
                            prefer_alternate_version=canonical["prefer_alternate_version"],
                            is_manual_request=canonical["is_manual_request"],
                            is_released=canonical["is_released"],
                            expected_release_date=canonical["expected_release_date"],
                            canonical_request_id=canonical["id"], status=canonical["status"],
                            admin_note=canonical["admin_note"], approved_by=canonical["approved_by"],
                            download_task_id=canonical["download_task_id"],
                            series_pack_offer=canonical.get("series_pack_offer"),
                        )
                        outcome = "joined"
                conn.commit()
                return result, outcome
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    @staticmethod
    def _count_quota_usage(conn: sqlite3.Connection, user_id: int, since: str) -> int:
        row = conn.execute(
            "SELECT COUNT(*) AS cnt FROM request_quota_usage WHERE user_id = ? AND created_at >= ?",
            (user_id, since),
        ).fetchone()
        return row["cnt"] if row else 0

    def count_quota_usage(self, user_id: int, since: str) -> int:
        """Weekly-limit slots this user has used since the given UTC timestamp."""
        conn = self._connect()
        try:
            return self._count_quota_usage(conn, user_id, since)
        finally:
            conn.close()

    def get_request(self, request_id: int) -> Optional[Dict[str, Any]]:
        """Get a single request by ID with requester info."""
        conn = self._connect()
        try:
            return self._get_request(conn, request_id)
        finally:
            conn.close()

    def _get_request(self, conn: sqlite3.Connection, request_id: int) -> Optional[Dict[str, Any]]:
        row = conn.execute(
            """SELECT r.*, u.username AS requester_username, u.display_name AS requester_display_name,
                      a.username AS handled_by_username, a.display_name AS handled_by_display_name,
                      1 + (
                          SELECT COUNT(*) FROM requests linked
                          WHERE linked.canonical_request_id = COALESCE(r.canonical_request_id, r.id)
                            AND linked.status NOT IN ('fulfilled','denied','failed','cancelled')
                      ) AS requester_count
               FROM requests r
               JOIN users u ON r.user_id = u.id
               LEFT JOIN users a ON r.approved_by = a.id
               WHERE r.id = ?""",
            (request_id,),
        ).fetchone()
        return dict(row) if row else None

    def get_request_group(
        self, request_id: int, active_only: bool = False,
    ) -> List[Dict[str, Any]]:
        """Return a canonical request and all its linked members."""
        conn = self._connect()
        try:
            canonical_id = _canonical_id_for_row(conn, request_id)
            if canonical_id is None:
                return []
            _validate_group_descendants(conn, canonical_id)
            conditions = ["(id = ? OR canonical_request_id = ?)"]
            params: list = [canonical_id, canonical_id]
            if active_only:
                conditions.append("status != 'cancelled'")
            rows = conn.execute(
                f"SELECT * FROM requests WHERE {' AND '.join(conditions)} "
                "ORDER BY created_at, id",
                params,
            ).fetchall()
            return [dict(row) for row in rows]
        finally:
            conn.close()

    def list_requests(
        self,
        user_id: Optional[int] = None,
        status: Optional[str] = None,
        limit: int = 100,
        offset: int = 0,
        include_hidden_from_admin: bool = False,
        include_hidden_completed_for_admin: bool = False,
        include_hidden_active_for_admin: bool = False,
        include_shared_prereleases: bool = False,
    ) -> List[Dict[str, Any]]:
        """List requests with optional filters. Returns list of request dicts.

        Args:
            user_id: Filter by specific user (None = all users for admin view)
            status: Filter by status
            limit: Max results
            offset: Result offset
            include_hidden_from_admin: If False and user_id is None (admin view),
                                      exclude requests hidden from admin
            include_hidden_active_for_admin: Surface active rows hidden by older clients
            include_shared_prereleases: Include other users' canonical pre-releases,
                                        excluding groups already represented by an owned row
        """
        conn = self._connect()
        try:
            conditions = []
            params: list = []
            if user_id is not None:
                visibility, visibility_params = _user_request_visibility(user_id, include_shared_prereleases)
                conditions.append(visibility)
                params.extend(visibility_params)
            else:
                conditions.append("r.canonical_request_id IS NULL")
                # Admin callers choose which previously hidden rows to surface.
                # The requests sidebar recovers active rows while preserving History removals.
                if not include_hidden_from_admin:
                    if include_hidden_completed_for_admin:
                        conditions.append(
                            "((r.hidden_from_admin = 0 OR r.hidden_from_admin IS NULL) "
                            "OR r.status IN ('fulfilled','denied','failed','cancelled'))"
                        )
                    elif include_hidden_active_for_admin:
                        conditions.append(_ADMIN_ACTIVE_VISIBILITY)
                    else:
                        conditions.append("(r.hidden_from_admin = 0 OR r.hidden_from_admin IS NULL)")
            if status is not None:
                conditions.append("r.status = ?")
                params.append(status)
            where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
            params.extend([limit, offset])
            rows = conn.execute(
                f"""SELECT r.*, u.username AS requester_username, u.display_name AS requester_display_name,
                           a.username AS handled_by_username, a.display_name AS handled_by_display_name,
                           1 + (
                               SELECT COUNT(*) FROM requests linked
                               WHERE linked.canonical_request_id = COALESCE(r.canonical_request_id, r.id)
                                 AND linked.status NOT IN ('fulfilled','denied','failed','cancelled')
                           ) AS requester_count
                    FROM requests r
                    JOIN users u ON r.user_id = u.id
                    LEFT JOIN users a ON r.approved_by = a.id
                    {where}
                    ORDER BY r.created_at DESC
                    LIMIT ? OFFSET ?""",
                params,
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def count_requests(
        self,
        user_id: Optional[int] = None,
        status: Optional[str] = None,
        include_shared_prereleases: bool = False,
        include_hidden_active_for_admin: bool = False,
    ) -> int:
        """Count requests with optional filters."""
        conn = self._connect()
        try:
            conditions = []
            params: list = []
            if user_id is not None:
                visibility, visibility_params = _user_request_visibility(user_id, include_shared_prereleases)
                conditions.append(visibility)
                params.extend(visibility_params)
            else:
                conditions.append("r.canonical_request_id IS NULL")
                if include_hidden_active_for_admin:
                    conditions.append(_ADMIN_ACTIVE_VISIBILITY)
            if status is not None:
                conditions.append("status = ?")
                params.append(status)
            where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
            row = conn.execute(
                f"SELECT COUNT(*) AS cnt FROM requests r {where}", params
            ).fetchone()
            return row["cnt"] if row else 0
        finally:
            conn.close()

    def get_request_counts(
        self, user_id: Optional[int] = None, include_shared_prereleases: bool = False,
        include_hidden_active_for_admin: bool = False,
    ) -> Dict[str, int]:
        """Get counts per status. Admins see all (user_id=None), users see own."""
        conn = self._connect()
        try:
            if user_id is not None:
                visibility, params = _user_request_visibility(user_id, include_shared_prereleases)
                rows = conn.execute(
                    f"SELECT r.status, COUNT(*) AS cnt FROM requests r WHERE {visibility} GROUP BY r.status",
                    params,
                ).fetchall()
            else:
                visibility = f" AND {_ADMIN_ACTIVE_VISIBILITY}" if include_hidden_active_for_admin else ""
                rows = conn.execute(
                    "SELECT r.status, COUNT(*) AS cnt FROM requests r "
                    f"WHERE r.canonical_request_id IS NULL{visibility} GROUP BY r.status"
                ).fetchall()
            counts: Dict[str, int] = {s: 0 for s in _VALID_STATUSES}
            total = 0
            for r in rows:
                counts[r["status"]] = r["cnt"]
                total += r["cnt"]
            counts["total"] = total
            return counts
        finally:
            conn.close()

    def get_unviewed_count(self, user_id: int) -> int:
        """Get count of requests with status updates since user last viewed."""
        conn = self._connect()
        try:
            # Get user's last viewed timestamp from users table
            user_row = conn.execute(
                "SELECT requests_last_viewed_at FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()

            if not user_row or not user_row["requests_last_viewed_at"]:
                # User has never viewed requests, count all their requests
                row = conn.execute(
                    "SELECT COUNT(*) AS cnt FROM requests WHERE user_id = ?",
                    (user_id,),
                ).fetchone()
                return row["cnt"] if row else 0

            # Count requests updated after last viewed time
            row = conn.execute(
                """SELECT COUNT(*) AS cnt FROM requests
                   WHERE user_id = ? AND updated_at > ?""",
                (user_id, user_row["requests_last_viewed_at"]),
            ).fetchone()
            return row["cnt"] if row else 0
        finally:
            conn.close()

    def update_request_status(
        self,
        request_id: int,
        status: str,
        admin_note: Optional[str] = None,
        approved_by: Optional[int] = None,
        download_task_id: Optional[str] = None,
        series_pack_offer: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        """Atomically update every non-cancelled member of a request group.

        series_pack_offer: pack title to offer, "" to clear, None to leave as is.
        """
        if status not in _VALID_STATUSES:
            raise ValueError(f"Invalid status: {status}")
        with self._lock:
            conn = self._connect()
            try:
                conn.execute("BEGIN IMMEDIATE")
                canonical_id = _canonical_id_for_row(conn, request_id)
                if canonical_id is None:
                    conn.rollback()
                    return None
                _validate_group_descendants(conn, canonical_id)

                sets = ["status = ?", "updated_at = CURRENT_TIMESTAMP"]
                params: list = [status]
                if admin_note is not None:
                    sets.append("admin_note = ?")
                    params.append(admin_note)
                if approved_by is not None:
                    sets.append("approved_by = ?")
                    params.append(approved_by)
                if download_task_id is not None:
                    sets.append("download_task_id = ?")
                    params.append(download_task_id)
                if series_pack_offer is not None:
                    sets.append("series_pack_offer = ?")
                    params.append(series_pack_offer or None)
                sets.append(
                    "completed_at = CURRENT_TIMESTAMP" if status in _TERMINAL_STATUSES else "completed_at = NULL"
                )
                params.extend([canonical_id, canonical_id])
                conn.execute(
                    f"UPDATE requests SET {', '.join(sets)} "
                    "WHERE (id = ? OR canonical_request_id = ?) AND status != 'cancelled'",
                    params,
                )
                if status == "denied":
                    # A denied request gives its weekly slot back.
                    conn.execute(
                        "DELETE FROM request_quota_usage WHERE request_id IN "
                        "(SELECT id FROM requests WHERE id = ? OR canonical_request_id = ?)",
                        (canonical_id, canonical_id),
                    )
                conn.commit()
                return self._get_request(conn, canonical_id)
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    def update_request_metadata(
        self,
        request_id: int,
        provider: Optional[str] = None,
        provider_id: Optional[str] = None,
        expected_release_date: Optional[str] = None,
        is_released: Optional[bool] = None,
        clear_expected_release_date: bool = False,
        hidden_from_admin: Optional[bool] = None,
    ) -> Optional[Dict[str, Any]]:
        """Atomically update shared metadata while retaining row-specific visibility."""
        with self._lock:
            conn = self._connect()
            try:
                conn.execute("BEGIN IMMEDIATE")
                canonical_id = _canonical_id_for_row(conn, request_id)
                if canonical_id is None:
                    conn.rollback()
                    return None
                _validate_group_descendants(conn, canonical_id)

                sets: list[str] = []
                params: list = []
                if provider is not None:
                    sets.append("provider = ?")
                    params.append(provider)
                if provider_id is not None:
                    sets.append("provider_id = ?")
                    params.append(provider_id)
                if expected_release_date is not None or clear_expected_release_date:
                    sets.append("expected_release_date = ?")
                    params.append(expected_release_date)
                if is_released is not None:
                    sets.append("is_released = ?")
                    params.append(1 if is_released else 0)
                if sets:
                    sets.append("updated_at = CURRENT_TIMESTAMP")
                    params.extend([canonical_id, canonical_id])
                    conn.execute(
                        f"UPDATE requests SET {', '.join(sets)} "
                        "WHERE (id = ? OR canonical_request_id = ?) AND status != 'cancelled'",
                        params,
                    )
                if hidden_from_admin is not None:
                    conn.execute(
                        "UPDATE requests SET hidden_from_admin = ?, updated_at = CURRENT_TIMESTAMP "
                        "WHERE id = ?",
                        (1 if hidden_from_admin else 0, request_id),
                    )
                conn.commit()
                return self._get_request(conn, canonical_id)
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    def _delete_request(
        self, request_id: int, user_id: Optional[int] = None,
    ) -> tuple[bool, Optional[Dict[str, Any]]]:
        """Delete a request group member and return whether it was deleted and its replacement."""
        with self._lock:
            conn = self._connect()
            try:
                conn.execute("BEGIN IMMEDIATE")
                target_query = "SELECT * FROM requests WHERE id = ?"
                target_params: tuple[int, ...] = (request_id,)
                if user_id is not None:
                    target_query += " AND user_id = ?"
                    target_params = (request_id, user_id)
                target = conn.execute(target_query, target_params).fetchone()
                if not target:
                    conn.rollback()
                    return False, None

                canonical_id = _canonical_id_for_row(conn, request_id)
                if canonical_id is None:
                    conn.rollback()
                    return False, None
                _validate_group_descendants(conn, canonical_id)
                remaining_canonical_id: Optional[int] = canonical_id
                if request_id == canonical_id:
                    active_statuses = tuple(sorted(_ACTIVE_GROUP_STATUSES))
                    placeholders = ", ".join("?" for _ in active_statuses)
                    replacement = conn.execute(
                        "SELECT id FROM requests WHERE canonical_request_id = ? "
                        f"ORDER BY status NOT IN ({placeholders}), created_at, id LIMIT 1",
                        (canonical_id, *active_statuses),
                    ).fetchone()
                    if replacement:
                        remaining_canonical_id = replacement["id"]
                        # Repoint before deletion so the self-referential foreign key
                        # cannot clear the linked members with ON DELETE SET NULL.
                        promotion_fields = (
                            "status", "content_type", "title", "author", "year", "cover_url",
                            "description", "isbn_10", "isbn_13", "provider", "provider_id",
                            "series_name", "series_position", "admin_note", "approved_by",
                            "download_task_id", "prefer_alternate_version", "completed_at",
                            "is_manual_request", "is_released", "expected_release_date",
                            "hidden_from_admin", "series_pack_offer",
                        )
                        sets = [f"{field} = ?" for field in promotion_fields]
                        sets.extend(["canonical_request_id = NULL", "updated_at = CURRENT_TIMESTAMP"])
                        conn.execute(
                            f"UPDATE requests SET {', '.join(sets)} WHERE id = ?",
                            [target[field] for field in promotion_fields] + [remaining_canonical_id],
                        )
                        conn.execute(
                            "UPDATE requests SET canonical_request_id = ? "
                            "WHERE canonical_request_id = ?",
                            (remaining_canonical_id, canonical_id),
                        )
                    else:
                        remaining_canonical_id = None
                conn.execute("DELETE FROM requests WHERE id = ?", (request_id,))
                conn.commit()
                if remaining_canonical_id is None:
                    return True, None
                return True, self._get_request(conn, remaining_canonical_id)
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    def delete_user_request(
        self, request_id: int, user_id: int,
    ) -> Optional[Dict[str, Any]]:
        """Delete an owned request and promote a linked member when necessary."""
        _, remaining = self._delete_request(request_id, user_id)
        return remaining

    def delete_request(self, request_id: int) -> bool:
        """Delete a request with group validation and canonical promotion."""
        was_deleted, _ = self._delete_request(request_id)
        return was_deleted

    def approve_due_prerelease_request(
        self, request_id: int, expected_release_date: str,
    ) -> Optional[Dict[str, Any]]:
        """Claim a pre-release group once, provided its release date has not changed."""
        with self._lock:
            conn = self._connect()
            try:
                conn.execute("BEGIN IMMEDIATE")
                canonical_id = _canonical_id_for_row(conn, request_id)
                if canonical_id is None:
                    conn.rollback()
                    return None
                row = self._get_request(conn, canonical_id)
                if row["status"] != "prerelease_requested" or row["expected_release_date"] != expected_release_date:
                    conn.rollback()
                    return None
                _validate_group_descendants(conn, canonical_id)
                conn.execute(
                    "UPDATE requests SET status = 'approved', is_released = 1, "
                    "expected_release_date = NULL, completed_at = NULL, hidden_from_admin = 0, "
                    "updated_at = CURRENT_TIMESTAMP "
                    "WHERE (id = ? OR canonical_request_id = ?) AND status = 'prerelease_requested'",
                    (canonical_id, canonical_id),
                )
                updated = self._get_request(conn, canonical_id)
                conn.commit()
                return updated
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    def hide_request_group_from_admin(self, request_id: int) -> Optional[Dict[str, Any]]:
        """Hide every request in a group and return its canonical request."""
        with self._lock:
            conn = self._connect()
            try:
                conn.execute("BEGIN IMMEDIATE")
                canonical_id = _canonical_id_for_row(conn, request_id)
                if canonical_id is None:
                    conn.rollback()
                    return None
                _validate_group_descendants(conn, canonical_id)
                conn.execute(
                    "UPDATE requests SET hidden_from_admin = 1 "
                    "WHERE id = ? OR canonical_request_id = ?",
                    (canonical_id, canonical_id),
                )
                canonical = self._get_request(conn, canonical_id)
                conn.commit()
                return canonical
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    def hide_request_from_admin(self, request_id: int) -> bool:
        """Hide a request from admin view. Returns True if updated."""
        return self.hide_request_group_from_admin(request_id) is not None

    def delete_requests_by_user(self, user_id: int) -> int:
        """Delete all requests for a user, promoting linked members of groups they own."""
        conn = self._connect()
        try:
            ids = [row["id"] for row in conn.execute(
                "SELECT id FROM requests WHERE user_id = ?", (user_id,)
            ).fetchall()]
        finally:
            conn.close()
        return sum(self.delete_request(request_id) for request_id in ids)

    def get_requests_by_download_task(self, task_id: str) -> List[Dict[str, Any]]:
        """Get all requests linked to a download task ID."""
        conn = self._connect()
        try:
            rows = conn.execute(
                """SELECT r.*, u.username AS requester_username, u.display_name AS requester_display_name
                   FROM requests r
                   JOIN users u ON r.user_id = u.id
                   WHERE r.download_task_id = ?""",
                (task_id,),
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()
