"""Bind signed-in Flask sessions to live user state in users.db."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Mapping, MutableMapping

from shelfmark.core.auth_modes import AUTH_MODE_NONE
from shelfmark.core.logger import setup_logger

if TYPE_CHECKING:
    from shelfmark.core.user_db import UserDB

logger = setup_logger(__name__)

SESSION_NONCE_KEY = "session_nonce"


def stamp_session_nonce(sess: MutableMapping[str, Any], user: Mapping[str, Any]) -> None:
    """Copy the user's current session nonce into a session."""
    sess[SESSION_NONCE_KEY] = user.get("session_nonce")


def _sign_out(sess: MutableMapping[str, Any], reason: str) -> bool:
    logger.info("Signed out session for user '%s': %s", sess.get("user_id"), reason)
    sess.clear()
    return False


def revalidate_session(
    sess: MutableMapping[str, Any],
    *,
    user_db: UserDB | None,
    auth_mode: str,
) -> bool:
    """Verify a signed-in session against users.db, refreshing is_admin or signing out.

    Returns False if the session was revoked/signed out, True otherwise.
    """
    if auth_mode == AUTH_MODE_NONE or "user_id" not in sess:
        return True

    if user_db is None:
        return _sign_out(sess, "the user database is unavailable")

    raw_id = sess.get("db_user_id")
    try:
        db_user_id = int(raw_id) if raw_id is not None and not isinstance(raw_id, bool) else None
    except (TypeError, ValueError):
        db_user_id = None
    if db_user_id is None:
        return _sign_out(sess, "the session is not linked to a user")

    user = user_db.get_user_auth_state(db_user_id)
    if user is None:
        return _sign_out(sess, f"user {db_user_id} no longer exists")

    nonce = user.get("session_nonce")
    if not nonce or sess.get(SESSION_NONCE_KEY) != nonce:
        return _sign_out(sess, f"sessions for user {db_user_id} were revoked")

    is_admin = user.get("role") == "admin"
    if sess.get("is_admin") != is_admin:
        logger.info(
            "Session for user '%s' updated is_admin=%s from current DB role",
            sess.get("user_id"),
            is_admin,
        )
        sess["is_admin"] = is_admin
    return True
