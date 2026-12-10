from __future__ import annotations

import gzip
import importlib
import sys
import types
from unittest.mock import patch

import pytest
from flask import jsonify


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


def _json_response(main, accept_encoding):
    headers = {"Accept-Encoding": accept_encoding} if accept_encoding else {}
    with main.app.test_request_context(headers=headers):
        return main.gzip_response(jsonify(items=["x" * 50] * 50))


def test_json_gzipped_only_when_accepted(main_module):
    gz = _json_response(main_module, "gzip, br")
    assert gz.headers["Content-Encoding"] == "gzip"
    assert "Accept-Encoding" in gz.headers["Vary"]
    assert b'"items"' in gzip.decompress(gz.get_data())

    plain = _json_response(main_module, None)
    assert "Content-Encoding" not in plain.headers
    assert b'"items"' in plain.get_data()


def test_assets_are_immutable_and_gzipped(main_module, tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "index-abc123.js").write_text("console.log(1);\n" * 100)

    with patch.object(main_module, "FRONTEND_DIST", str(tmp_path)):
        client = main_module.app.test_client()
        gz = client.get("/assets/index-abc123.js", headers={"Accept-Encoding": "gzip"})
        plain = client.get("/assets/index-abc123.js")

    for resp in (gz, plain):
        assert resp.status_code == 200
        assert resp.headers["Cache-Control"] == "public, max-age=31536000, immutable"
    assert gz.headers["Content-Encoding"] == "gzip"
    assert gzip.decompress(gz.get_data()) == plain.get_data()
    assert "Content-Encoding" not in plain.headers
