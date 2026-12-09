from __future__ import annotations

import importlib
import sys
import types
from typing import Any
from unittest.mock import Mock, patch

import pytest


def _as_response(result: Any):
    if isinstance(result, tuple) and len(result) == 2:
        resp, status = result
        resp.status_code = status
        return resp
    return result


@pytest.fixture(scope="module")
def main_module():
    fake_bs4 = types.ModuleType("bs4")
    fake_bs4.BeautifulSoup = object
    fake_bs4.NavigableString = object
    fake_bs4.Tag = object
    sys.modules.setdefault("bs4", fake_bs4)

    import shelfmark.download.orchestrator as orchestrator

    with patch.object(orchestrator, "start"):
        sys.modules.pop("shelfmark.main", None)
        import shelfmark.main as main

        importlib.reload(main)
        return main


class TestQueueScoping:
    def test_post_download_queues_same_as_get(self, main_module):
        with patch.object(main_module, "get_auth_mode", return_value="builtin"):
            with patch.object(
                main_module.user_db,
                "get_user_auth_state",
                return_value={"id": 5, "username": "alice", "role": "user", "session_nonce": "nonce-5"},
            ):
                with patch.object(main_module.backend, "queue_book", return_value=(True, None)) as mock_queue_book:
                    with main_module.app.test_client() as client:
                        with client.session_transaction() as session:
                            session["user_id"] = "alice"
                            session["db_user_id"] = 5
                            session["is_admin"] = False
                            session["session_nonce"] = "nonce-5"
                        resp = client.post("/api/download?id=book-123&priority=2")
                        data = resp.get_json()

        assert resp.status_code == 200
        assert data == {"status": "queued", "priority": 2}
        mock_queue_book.assert_called_once_with(
            "book-123",
            2,
            user_id=5,
            username="alice",
        )


class TestCoverProxyValidation:
    def test_cover_proxy_rejects_private_address_targets(self, main_module):
        encoded = "aHR0cDovLzEyNy4wLjAuMTo4MDgwL2NvdmVyLnBuZw=="

        with main_module.app.test_request_context(f"/api/covers/test-id?url={encoded}"):
            resp = _as_response(main_module.api_cover("test-id"))
            data = resp.get_json()

        assert resp.status_code == 400
        assert "invalid" in data["error"].lower()


class TestLocalDownloadOwnership:
    """/api/localdownload serves a queued file only to its owner or an admin (upstream c1315a2)."""

    def _call(self, main_module, tmp_path, *, owner_id, session_user_id, is_admin):
        book = tmp_path / "book.epub"
        book.write_bytes(b"EPUB-BYTES")
        task = Mock(user_id=owner_id, username=f"user{owner_id}")
        task.get_filename.return_value = "Dune.epub"
        with patch.object(main_module, "get_auth_mode", return_value="builtin"), \
                patch.object(main_module.backend, "get_book_path", return_value=(str(book), task)):
            with main_module.app.test_request_context("/api/localdownload?id=task-1"):
                main_module.session["user_id"] = f"user{session_user_id}"
                main_module.session["db_user_id"] = session_user_id
                main_module.session["is_admin"] = is_admin
                resp = _as_response(main_module.api_local_download())
                resp.direct_passthrough = False
                return resp

    def test_owner_gets_streamed_file(self, main_module, tmp_path):
        resp = self._call(main_module, tmp_path, owner_id=5, session_user_id=5, is_admin=False)
        assert resp.status_code == 200
        assert resp.get_data() == b"EPUB-BYTES"
        assert "Dune.epub" in resp.headers["Content-Disposition"]

    def test_other_user_gets_404(self, main_module, tmp_path):
        resp = self._call(main_module, tmp_path, owner_id=99, session_user_id=5, is_admin=False)
        assert resp.status_code == 404

    def test_admin_can_fetch_any_task(self, main_module, tmp_path):
        resp = self._call(main_module, tmp_path, owner_id=99, session_user_id=1, is_admin=True)
        assert resp.status_code == 200

    def test_missing_file_is_404(self, main_module):
        with patch.object(main_module, "get_auth_mode", return_value="builtin"), \
                patch.object(main_module.backend, "get_book_path", return_value=(None, None)):
            with main_module.app.test_request_context("/api/localdownload?id=nope"):
                main_module.session["user_id"] = "user5"
                main_module.session["db_user_id"] = 5
                main_module.session["is_admin"] = False
                resp = _as_response(main_module.api_local_download())
        assert resp.status_code == 404


def test_get_book_path_clears_missing_file(tmp_path):
    from shelfmark.download import orchestrator

    task = Mock(download_path=str(tmp_path / "gone.epub"))
    with patch.object(orchestrator, "book_queue") as queue:
        queue.get_task.return_value = task
        assert orchestrator.get_book_path("t1") == (None, task)
    assert task.download_path is None
