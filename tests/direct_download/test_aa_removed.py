"""Verify Anna's Archive is excluded from app search criteria and non-AA network init."""

from types import SimpleNamespace
from unittest.mock import Mock

from shelfmark.core import open_slum
from shelfmark.core.request_routes import find_release_candidates
from shelfmark.download import http, network
from shelfmark.release_sources import list_available_sources
from shelfmark.release_sources.direct_download import DirectDownloadSource


def test_direct_download_source_is_unregistered_and_unavailable():
    sources = list_available_sources()
    assert all(src["name"] != "direct_download" for src in sources)

    source = DirectDownloadSource()
    assert source.is_available() is False
    assert source.can_be_default is False


def test_ebook_request_search_never_queries_annas_archive(monkeypatch):
    import shelfmark.release_sources.direct_download as dd

    monkeypatch.setattr(
        dd,
        "search_books",
        Mock(side_effect=AssertionError("Anna's Archive must not be searched")),
    )
    # Disable all other ebook sources so only the absence of direct_download is exercised.
    for mod_path, flag in (
        ("shelfmark.release_sources.libgen.source.config", "LIBGEN_SEARCH_ENABLED"),
        ("shelfmark.release_sources.zlib.source.config", "ZLIB_SEARCH_ENABLED"),
        ("shelfmark.release_sources.prowlarr.source.config", "PROWLARR_ENABLED"),
    ):
        monkeypatch.setattr(mod_path, {flag: False})

    book = SimpleNamespace(
        title="Dune",
        authors=["Frank Herbert"],
        series_name=None,
        series_position=None,
        isbn_10=None,
        isbn_13=None,
        cover_url=None,
        publish_year=1965,
        provider="hardcover",
    )
    candidates, note = find_release_candidates(book, "ebook", set(), "Request #1")
    assert candidates == []
    assert note == "No ebook download sources are enabled. Check settings."


def test_network_init_and_non_aa_http_do_not_probe_aa(monkeypatch):
    init_aa_mock = Mock(side_effect=AssertionError("init_aa must not be called"))
    selector_mock = Mock(side_effect=AssertionError("AAMirrorSelector must not be constructed"))

    monkeypatch.setattr(network, "_initialized", False)
    monkeypatch.setattr(network, "init_dns", Mock())
    monkeypatch.setattr(network, "init_aa", init_aa_mock)
    network.init()
    init_aa_mock.assert_not_called()

    monkeypatch.setattr(http.network, "AAMirrorSelector", selector_mock)
    monkeypatch.setattr(http.network, "ensure_public_destination", Mock())
    fake_resp = Mock(
        status_code=200,
        is_redirect=False,
        text="<html>ok</html>",
        url="https://libgen.li/index.php",
    )
    fake_resp.raise_for_status = Mock()
    monkeypatch.setattr(http.requests, "get", Mock(return_value=fake_resp))

    html = http.html_get_page(
        "https://libgen.li/index.php",
        retry=1,
        use_bypasser=False,
        allow_bypasser_fallback=False,
        success_delay=0,
    )
    assert html == "<html>ok</html>"

    dl_resp = Mock(
        status_code=200,
        headers={"content-length": "4", "content-type": "application/epub+zip"},
    )
    dl_resp.raise_for_status = Mock()
    dl_resp.iter_content = Mock(return_value=[b"book"])
    monkeypatch.setattr(http.requests, "get", Mock(return_value=dl_resp))
    data = http.download_url("https://libgen.li/get.php?md5=abc&key=123")
    assert data is not None
    assert data.getvalue() == b"book"
    selector_mock.assert_not_called()


def test_open_slum_report_omits_annas_archive(monkeypatch):
    from datetime import datetime, timezone

    monkeypatch.setattr(
        open_slum,
        "_read",
        lambda: (
            datetime.now(timezone.utc),
            {"libgen.gl": "UP", "annas-archive.gl": "DOWN"},
        ),
    )
    result = open_slum.report()
    assert result["success"] is True
    groups = {row["group"] for row in result["mirrorStatus"]}
    assert "Anna’s Archive" not in groups
    assert "Anna's Archive" not in groups
    assert all("annas-archive" not in row["host"] for row in result["mirrorStatus"])


def test_toggling_open_slum_order_does_not_probe_aa(monkeypatch):
    import shelfmark.config.settings  # noqa: F401
    from shelfmark.core.config import config as config_obj
    from shelfmark.core.settings_registry import update_settings

    monkeypatch.setattr("shelfmark.core.settings_registry.save_config_file", lambda _tab, _values: True)
    monkeypatch.setattr(config_obj, "refresh", lambda: None)
    init_aa_mock = Mock(side_effect=AssertionError("init_aa must not be called"))
    monkeypatch.setattr(network, "init_aa", init_aa_mock)

    result = update_settings("mirrors", {"OPEN_SLUM_ORDER": True})
    assert result["success"] is True
    init_aa_mock.assert_not_called()
