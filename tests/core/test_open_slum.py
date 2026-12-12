from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import pytest
import requests

from shelfmark.core import open_slum as slum


def page(rows, age=0):
    stamp = datetime.now(timezone.utc) - timedelta(minutes=age)
    return (''.join(f'<li class="domain-item-dense"><a class="domain-link" href="https://{host}"></a>'
                    f'<span class="mini-timeline-inline">UP</span>'
                    f'<a class="status-badge compact">{state}</a></li>' for host, state in rows)
            + f'<div class="footer">Generated at {stamp.isoformat()} | region</div>')


@pytest.fixture(autouse=True)
def reset(monkeypatch):
    monkeypatch.setattr(slum, "_searches", slum.CacheService())
    monkeypatch.setattr(slum, "_snapshot", None)
    monkeypatch.setattr(slum, "_retry_at", 0)
    monkeypatch.setattr(slum, "_fetch", Mock(side_effect=AssertionError("unexpected network")))


def test_status_is_advisory_and_cannot_add_hosts(monkeypatch):
    fetch = Mock(return_value=page([("libgen.gl", "DOWN"), ("libgen.li", "PROTECTED"),
                                    ("libgen.la", "UP"), ("libgen.bz", "DEGRADED"),
                                    ("other.example", "UP"), ("libgen.vg", "NEW")]))
    monkeypatch.setattr(slum, "_fetch", fetch)
    urls = ["https://libgen.gl", "https://libgen.li", "https://libgen.la",
            "https://custom.example", "https://libgen.bz", "https://libgen.vg"]
    assert slum.order(urls, enabled=False) == urls
    fetch.assert_not_called()
    assert slum.order(urls, enabled=True) == [urls[i] for i in [2, 1, 3, 5, 4, 0]]
    result = slum.report()
    assert result["success"] and "other.example" not in str(result)
    assert "PROTECTED" in str(result) and "DOWN" in str(result)
    fetch.assert_called_once_with()


@pytest.mark.parametrize("bad", ["challenge", page([("libgen.gl", "UP")], 75),
                                page([("libgen.gl", "UP")], -30), requests.Timeout()])
def test_unusable_monitor_preserves_order_and_backs_off(monkeypatch, bad):
    fetch = Mock(side_effect=[bad])
    monkeypatch.setattr(slum, "_fetch", fetch)
    urls = ["https://libgen.la", "https://libgen.gl"]
    assert slum.order(urls, enabled=True) == urls
    assert not slum.report()["success"]
    fetch.assert_called_once_with()


@pytest.mark.parametrize("pin", ["auto", "https://annas-archive.gl"])
def test_aa_auto_respects_pins_and_never_adds_hosts(monkeypatch, pin):
    from shelfmark.download import network

    urls = ["https://annas-archive.gl", "https://annas-archive.pk"]
    fetch = Mock(return_value=page([("annas-archive.gl", "DOWN"), ("annas-archive.pk", "UP"),
                                    ("other.example", "UP")]))
    monkeypatch.setattr(slum, "_fetch", fetch)
    monkeypatch.setattr(network, "app_config", {"AA_BASE_URL": pin, "OPEN_SLUM_ORDER": True})
    monkeypatch.setattr(network, "_build_aa_urls", lambda: urls.copy())
    monkeypatch.setattr(network, "_save_state", Mock())
    monkeypatch.setattr(network, "get_proxies", lambda url: {})
    monkeypatch.setattr(network, "state", {"aa_base_url": urls[0]})
    for key in ("_aa_urls", "_aa_base_url", "_current_aa_url_index"):
        monkeypatch.setattr(network, key, getattr(network, key))
    probe = Mock(return_value=Mock(status_code=200))
    monkeypatch.setattr(network.requests, "get", probe)
    network._initialize_aa_state()
    assert set(network._aa_urls) == set(urls)
    if pin == "auto":
        assert network._aa_base_url == urls[1]
        assert probe.call_args.args[0] == urls[1]
    else:
        assert network._aa_base_url == pin
        fetch.assert_not_called()
        probe.assert_not_called()


def test_unavailable_monitor_does_not_discard_recent_report(monkeypatch):
    fetch = Mock(side_effect=[page([("libgen.gl", "DOWN")]), requests.Timeout()])
    monkeypatch.setattr(slum, "_fetch", fetch)
    before = slum.report()
    monkeypatch.setattr(slum, "_retry_at", 0)
    assert slum.report() == before
    assert fetch.call_count == 2


def test_local_catalog_evidence_outweighs_remote_status_and_expires(monkeypatch):
    from shelfmark.release_sources.libgen import scraper

    monkeypatch.setattr(slum, "_fetch", Mock(return_value=page([("libgen.gl", "UP"), ("libgen.la", "DOWN")])))
    monkeypatch.setattr(scraper, "fetch_page", Mock(side_effect=[
        "<title>Welcome to nginx!</title>", '<table id="tablelibgen"></table>',
    ]))
    urls = ["https://libgen.gl", "https://libgen.la"]
    scraper.search_libgen("private test title", urls, max_results=10)
    result = slum.report()
    rows = {row["host"]: row for row in result["mirrorStatus"]}
    assert rows["libgen.gl"]["local"] == "No catalog"
    assert rows["libgen.la"]["local"] == "Catalog verified"
    assert "private test title" not in str(result)
    assert slum.order(urls, enabled=True) == urls[::-1]
    now = slum.time.time()
    monkeypatch.setattr(slum.time, "time", lambda: now + 601)
    assert slum.order(urls, enabled=True) == urls
