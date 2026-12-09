"""Unit tests for Commit 3 security hardening fixes."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

from shelfmark.core.models import build_filename, normalize_format, resolve_staged_path
from shelfmark.core.path_mappings import RemotePathMapping, remap_remote_to_local_with_match
from shelfmark.core.redaction import redact_secrets, safe_url, strip_links
from shelfmark.core.session_auth import revalidate_session, stamp_session_nonce
from shelfmark.core.socketio_origins import build_cors_allowed_origins
from shelfmark.core.user_db import UserDB, hash_admin_reset_code
from shelfmark.download.clients.torrent_utils import _check_torrent_fetch_hop, _is_trusted_torrent_fetch_url


def test_normalize_format_and_resolve_staged_path(tmp_path: Path):
    assert normalize_format(".EPUB") == "epub"
    assert normalize_format("/../../etc/passwd") is None
    assert normalize_format("epub/../../x") is None
    assert build_filename("Title", fmt="/../../x") == "Title"
    assert resolve_staged_path(tmp_path, "book.epub") == tmp_path / "book.epub"
    with pytest.raises(ValueError):
        resolve_staged_path(tmp_path, "../escape.epub")


def test_path_mappings_blocks_traversal(tmp_path: Path):
    mapping = RemotePathMapping(host="qbittorrent", remote_path="/downloads", local_path=str(tmp_path))
    remapped, matched = remap_remote_to_local_with_match(
        mappings=[mapping],
        host="qbittorrent",
        remote_path="/downloads/../../etc/passwd",
    )
    assert matched is True
    assert remapped is None


def test_socketio_origins_default_and_extra():
    assert build_cors_allowed_origins([]) is None
    assert build_cors_allowed_origins(["*"]) == "*"
    checker = build_cors_allowed_origins(["https://books.example.com"])
    assert callable(checker)
    assert checker("https://books.example.com", {"HTTP_HOST": "internal:8084"}) is True
    assert checker("https://evil.example", {"HTTP_HOST": "internal:8084"}) is False


def test_session_revalidation_revokes_on_password_change_and_syncs_role(tmp_path: Path):
    db = UserDB(str(tmp_path / "users.db"))
    db.initialize()
    user = db.create_user(username="alice", password_hash="hash1", role="admin")
    sess = {"user_id": "alice", "db_user_id": user["id"], "is_admin": True}
    stamp_session_nonce(sess, user)

    assert revalidate_session(sess, user_db=db, auth_mode="builtin") is True

    # Role demotion updates session in place without signing out
    db.update_user(user["id"], role="user")
    assert revalidate_session(sess, user_db=db, auth_mode="builtin") is True
    assert sess["is_admin"] is False

    # Password change rotates session_nonce and invalidates existing sessions
    db.update_user(user["id"], password_hash="hash2")
    assert revalidate_session(sess, user_db=db, auth_mode="builtin") is False
    assert sess == {}


def test_admin_reset_codes_are_hashed_and_consumable(tmp_path: Path):
    db = UserDB(str(tmp_path / "users.db"))
    db.initialize()
    user = db.create_user(username="bob", password_hash="hash1", role="user")

    plaintext = "secret-admin-code"
    db.create_password_reset_code(
        user_id=user["id"],
        code=hash_admin_reset_code(plaintext),
        created_by=None,
        expires_at="2099-01-01 00:00:00",
    )
    listed = db.list_password_reset_codes()
    assert listed[0]["code"] == "(shown once when created)"

    consumed = db.consume_password_reset_code("bob", plaintext)
    assert consumed is not None
    assert consumed["username"] == "bob"
    # One-time use
    assert db.consume_password_reset_code("bob", plaintext) is None


def test_redaction_masks_credentials():
    assert "apikey=(removed)" in redact_secrets("https://idx.example/dl?apikey=supersecret&id=1")
    assert "://(removed)@proxy" in redact_secrets("socks5://user:pass@proxy:1080")
    assert "/webhooks/123/(removed)" in redact_secrets(
        "https://discord.com/api/webhooks/123/abcdefghijklmnopqrstuvwxyz123456"
    )
    assert safe_url("https://idx.example/dl?passkey=abc") == "https://idx.example/dl"
    assert "(link removed)" in strip_links("401 for url: https://idx.example/dl?apikey=abc")


def test_torrent_fetch_hop_blocks_private_and_allows_trusted_prowlarr():
    with patch("shelfmark.download.clients.torrent_utils.config.get", return_value="http://192.168.1.50:9696"):
        assert _is_trusted_torrent_fetch_url("http://192.168.1.50:9696/1/download?apikey=x") is True
        assert _is_trusted_torrent_fetch_url("http://192.168.1.99:9696/dl") is False

    # Trusted Prowlarr LAN origin is exempt
    _check_torrent_fetch_hop("http://192.168.1.50:9696/dl", trusted=True)

    # Untrusted loopback/private IP is blocked
    with pytest.raises(ValueError, match="not public"):
        _check_torrent_fetch_hop("http://127.0.0.1/secret.torrent", trusted=False)
    with pytest.raises(ValueError, match="not http or https"):
        _check_torrent_fetch_hop("file:///etc/passwd", trusted=False)
