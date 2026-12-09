"""Authentication mode, auth-source normalization, and admin access policy helpers."""

from __future__ import annotations

import os
import sqlite3
from typing import Any, Mapping

AUTH_MODE_NONE = "none"
AUTH_MODE_UNAVAILABLE = "unavailable"
AUTH_SOURCE_BUILTIN = "builtin"
AUTH_SOURCE_OIDC = "oidc"
AUTH_SOURCE_PROXY = "proxy"
AUTH_SOURCE_CWA = "cwa"
AUTH_SOURCES = (
    AUTH_SOURCE_BUILTIN,
    AUTH_SOURCE_OIDC,
    AUTH_SOURCE_PROXY,
    AUTH_SOURCE_CWA,
)
AUTH_SOURCE_SET = frozenset(AUTH_SOURCES)
_ALWAYS_ADMIN_SETTINGS_TABS = frozenset({"security", "users"})


def has_local_password_admin(user_db: Any | None = None) -> bool:
    """Return True when at least one local admin with a password exists.

    Uses a lightweight single-row SQL check (never scans all users or re-runs DB
    migrations on every request).
    """
    try:
        if user_db is not None:
            if hasattr(user_db, "has_local_password_admin"):
                return bool(user_db.has_local_password_admin())
            return any(
                user.get("password_hash") and user.get("role") == "admin"
                for user in user_db.list_users()
            )

        config_root = os.environ.get("CONFIG_DIR", "/config")
        db_path = os.path.join(config_root, "users.db")
        if not os.path.exists(db_path):
            return False
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=5.0)
        try:
            row = conn.execute(
                "SELECT 1 FROM users WHERE role = 'admin' AND password_hash IS NOT NULL AND password_hash != '' LIMIT 1"
            ).fetchone()
            return row is not None
        finally:
            conn.close()
    except Exception:
        return False


def normalize_auth_source(
    source: Any,
    oidc_subject: Any = None,
) -> str:
    """Resolve a stable auth source value from persisted fields."""
    normalized = str(source or "").strip().lower()
    if normalized in AUTH_SOURCE_SET:
        return normalized
    if oidc_subject:
        return AUTH_SOURCE_OIDC
    return AUTH_SOURCE_BUILTIN


def determine_auth_mode(
    security_config: Mapping[str, Any],
    cwa_db_path: Any | None = None,
    *,
    has_local_admin: bool = True,
) -> str:
    """Determine active auth mode from security config, failing CLOSED on unknown values.

    Only an explicit AUTH_METHOD='none' (or unset/empty on fresh install) disables auth.
    An unrecognized value resolves to 'unavailable' so endpoints fail closed instead of
    opening anonymously.
    """
    raw = security_config.get("AUTH_METHOD")
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return AUTH_MODE_NONE

    auth_mode = str(raw).strip().lower()
    if auth_mode == AUTH_MODE_NONE:
        return AUTH_MODE_NONE
    if auth_mode == AUTH_SOURCE_BUILTIN:
        return AUTH_SOURCE_BUILTIN
    return AUTH_MODE_UNAVAILABLE


def load_active_auth_mode(user_db: Any | None = None) -> str:
    """Load security config and resolve active auth mode, failing closed on error."""
    from shelfmark.core.settings_registry import load_config_file

    try:
        security_config = load_config_file("security")
        return determine_auth_mode(security_config)
    except Exception:
        return AUTH_MODE_UNAVAILABLE


def is_settings_or_onboarding_path(path: str) -> bool:
    """Return True when request path targets protected admin settings routes."""
    return path.startswith("/api/settings")


def get_settings_tab_from_path(path: str) -> str | None:
    """Extract tab name from /api/settings/<tab>[...] paths."""
    if not path.startswith("/api/settings/"):
        return None

    suffix = path[len("/api/settings/"):]
    if not suffix:
        return None

    return suffix.split("/", 1)[0] or None


def should_restrict_settings_to_admin(
    _users_config: Mapping[str, Any],
) -> bool:
    """Settings are always admin-only."""
    return True


def requires_admin_for_settings_access(
    path: str,
    users_config: Mapping[str, Any],
) -> bool:
    """Return whether this settings request requires admin privileges."""
    tab_name = get_settings_tab_from_path(path)
    if tab_name in _ALWAYS_ADMIN_SETTINGS_TABS:
        return True

    return should_restrict_settings_to_admin(users_config)


def get_auth_check_admin_status(
    _auth_mode: str,
    _users_config: Mapping[str, Any],
    session_data: Mapping[str, Any],
) -> bool:
    """Resolve /api/auth/check `is_admin` as the session's real admin role."""
    if "user_id" not in session_data:
        return False

    return bool(session_data.get("is_admin", False))
