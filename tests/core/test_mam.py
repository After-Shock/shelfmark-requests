"""Tracker tests use a fake transport. No account or network is needed."""

import json
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest
import requests
from flask import Flask

from shelfmark.core import mam, request_routes

BOOK = {"id": 8, "title": "North", "author": "Jane Reader", "content_type": "ebook",
        "status": "failed", "admin_note": "no release", "updated_at": "2026-01-01"}
ROW = {"id": "123", "main_cat": "14", "title": "North", "author_info": '{"3":"Jane Reader"}',
       "filetypes": "epub", "seeders": "4", "size": "1048576", "dl": "PRIVATE-HASH"}


@pytest.fixture
def api(monkeypatch, tmp_path):
    monkeypatch.setattr(mam, "CONFIG_DIR", tmp_path)
    path = tmp_path / "mam.json"
    path.write_text(json.dumps({"enabled": True, "admin_user_id": 7, "mam_id": "private-session"}))
    path.chmod(0o600)
    monkeypatch.setattr(request_routes, "_get_auth_mode", lambda: "builtin")
    send = Mock()
    monkeypatch.setattr(requests.Session, "request", send)
    response = send.return_value
    response.status_code = 200
    response.json.return_value = {"data": [ROW]}
    monkeypatch.setattr(mam, "tracker", mam.Tracker())
    return send


def test_private_fallback_disabled_without_opt_in(api):
    path = mam.CONFIG_DIR / "mam.json"
    path.chmod(0o644)
    assert mam.account() is None
    path.chmod(0o600)
    path.write_text('{"enabled":false,"admin_user_id":7,"mam_id":"test"}')
    assert mam.account() is None
    path.unlink()
    assert mam.account() is None
    api.assert_not_called()


@pytest.mark.parametrize("kind, category", [("ebook", 14), ("audiobook", 13)])
def test_search_only_once_and_only_matching_category(api, kind, category):
    req = dict(BOOK, content_type=kind)
    row = dict(ROW, main_cat=str(category), name="North", filetype="mp3 m4a")
    del row["title"], row["filetypes"]
    api.return_value.json.return_value = {"data": [row, dict(row, main_cat="15"), dict(row, id="1&fl")]}
    owner = mam.account()
    mam.tracker.prepare_review(owner, req, req["admin_note"])
    hits = mam.tracker.review_for(owner, req)["hits"]
    assert [hit["id"] for hit in hits] == ["123"]
    assert hits[0]["author"] == "Jane Reader"
    assert "PRIVATE-HASH" not in json.dumps(hits)
    assert mam.tracker.search(mam.account(), "North Jane Reader", category) == hits
    api.assert_called_once()
    args, kwargs = api.call_args
    assert args == ("POST", "https://www.myanonamouse.net/tor/js/loadSearchJSONbasic.php",)
    assert kwargs["allow_redirects"] is False and kwargs["timeout"]
    assert kwargs["cookies"] == {"mam_id": "private-session"}
    assert kwargs["json"]["tor"]["main_cat"] == [category]
    assert kwargs["json"]["tor"]["text"] == "North Jane Reader"
    assert kwargs["json"]["tor"]["searchType"] == "active"
    assert "dlLink" not in kwargs["json"]


def test_no_offer_for_inactive_results_or_paused_accounts(api):
    api.return_value.json.return_value = {"data": [dict(ROW, seeders="0"), dict(ROW, id=124)]}
    owner = mam.account()
    mam.tracker.prepare_review(owner, BOOK, BOOK["admin_note"])
    assert [h["id"] for h in mam.tracker.review_for(owner, BOOK)["hits"]] == ["124"]
    mam.tracker.rejected = owner.key
    assert not mam.tracker.review_for(owner, BOOK)["hits"]
    assert mam.tracker.download(owner, BOOK, "124") is None
    api.assert_called_once()


def test_only_cached_usable_offer_notifies_admin_without_tracker_info(api, monkeypatch):
    db, send = Mock(), Mock()
    db.get_request.return_value = db.update_request_status.return_value = BOOK
    monkeypatch.setattr(request_routes, "_send_pushover", send)
    monkeypatch.setattr(request_routes, "_broadcast_request_update", Mock())
    monkeypatch.setattr(request_routes, "_send_group_status_notifications", Mock())
    owner = mam.account()
    mam.tracker.prepare_review(owner, BOOK, BOOK["admin_note"])
    request_routes._set_request_status(db, None, BOOK["id"], "failed")
    send.assert_called_once_with(BOOK, None, "Approval Required")
    mam.tracker.reviews.invalidate(str(BOOK["id"]))
    request_routes._set_request_status(db, None, BOOK["id"], "failed")
    send.assert_called_once()
    api.assert_called_once()


@pytest.mark.parametrize("code", [302, 401, 403, 429, 503])
def test_rejection_never_retried_or_echoed(api, code):
    api.return_value.status_code = code
    for request_id in (1, 2):
        with pytest.raises(mam.TrackerError) as exc:
            mam.tracker.search(mam.account(), str(request_id), 14)
        assert "private-session" not in str(exc.value)
    api.assert_called_once()


def test_timeout_is_not_retried(api):
    api.side_effect = requests.Timeout("private-session")
    with pytest.raises(mam.TrackerError) as exc:
        mam.tracker.search(mam.account(), "North Jane Reader", 14)
    assert "private-session" not in str(exc.value)
    api.assert_called_once()


def test_empty_search_is_cached(api):
    api.return_value.json.return_value = {"error": "Nothing returned, out of 10"}
    for _ in range(2):
        assert mam.tracker.search(mam.account(), "North Jane Reader", 14) == []
    api.assert_called_once()


@pytest.fixture
def app(api):
    app = Flask(__name__)
    app.config.update(TESTING=True, SECRET_KEY="test")
    db = app.request_db = MagicMock()
    db.get_request.return_value = dict(BOOK)
    db.list_requests.return_value = [dict(BOOK)]
    db.count_requests.return_value = 1
    request_routes.register_request_routes(app, db, MagicMock())
    return app


def client_for(app, uid=7, admin=True):
    client = app.test_client()
    with client.session_transaction() as sess:
        sess.update(user_id="user", db_user_id=uid, is_admin=admin)
    return client


DOWNLOAD = "/api/requests/8/mam/download"
APPROVAL = {"tid": "123", "confirm_seeding": True}
TORRENT = b"d8:announce8:fake-url4:infod4:name5:North7:privatei1eee"


def test_only_designated_admin_can_see_or_approve(app, api, monkeypatch):
    mam.tracker.prepare_review(mam.account(), BOOK, BOOK["admin_note"])
    for client in (client_for(app, 2), client_for(app, 7, False)):
        assert "mam_review" not in client.get("/api/requests").json["requests"][0]
        assert client.post(DOWNLOAD, json=APPROVAL).status_code == 403
    owner = client_for(app)
    listing = owner.get("/api/requests")
    assert listing.cache_control.no_store
    assert listing.json["requests"][0]["mam_review"]["hits"][0]["id"] == "123"
    assert "mam_review" not in app.request_db.list_requests.return_value[0]
    assert b"private-session" not in listing.data and b"PRIVATE-HASH" not in listing.data
    monkeypatch.setattr(request_routes, "_get_auth_mode", lambda: "none")
    assert owner.post(DOWNLOAD, json=APPROVAL).status_code == 403
    api.assert_called_once()


def test_approval_is_one_shot_and_only_for_the_offered_torrent(app, api):
    mam.tracker.prepare_review(mam.account(), BOOK, BOOK["admin_note"])
    owner = client_for(app)
    assert owner.post(DOWNLOAD, json={"tid": "123"}).status_code == 400
    assert owner.post(DOWNLOAD, json=dict(APPROVAL, confirm_seeding="true")).status_code == 400
    for invalid in ("999", "123&fl", None):
        assert owner.post(DOWNLOAD, json=dict(APPROVAL, tid=invalid)).status_code == 409
    assert owner.post(DOWNLOAD, data={"tid": "123"}).status_code == 400
    assert owner.post(DOWNLOAD, json=APPROVAL, headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    api.assert_called_once()
    api.return_value.content = TORRENT
    response = owner.post(DOWNLOAD, json=APPROVAL)
    assert response.data == TORRENT and response.cache_control.no_store
    assert response.mimetype == "application/x-bittorrent"
    assert api.call_args.args == ("GET", "https://www.myanonamouse.net/tor/download.php")
    assert api.call_args.kwargs["params"] == {"tid": "123"}
    assert api.call_args.kwargs["allow_redirects"] is False
    assert api.call_args.kwargs["cookies"] == {"mam_id": "private-session"}
    assert owner.post(DOWNLOAD, json=APPROVAL).status_code == 409
    assert api.call_count == 2


@pytest.mark.parametrize("change", [{"status": "denied"}, {"hidden_from_admin": True},
                                     {"series_pack_offer": "Pack"}, {"admin_note": "other error"}])
def test_stale_approval_never_downloads(app, api, change):
    mam.tracker.prepare_review(mam.account(), BOOK, BOOK["admin_note"])
    app.request_db.get_request.return_value.update(change)
    assert client_for(app).post(DOWNLOAD, json=APPROVAL).status_code == 409
    api.assert_called_once()


def test_invalid_torrent_stops_further_calls(app, api):
    mam.tracker.prepare_review(mam.account(), BOOK, BOOK["admin_note"])
    api.return_value.content = b"<html>private-session</html>"
    owner = client_for(app)
    response = owner.post(DOWNLOAD, json=APPROVAL)
    assert response.status_code == 502 and b"private-session" not in response.data
    assert owner.post(DOWNLOAD, json=APPROVAL).status_code == 409
    assert api.call_count == 2


@pytest.mark.parametrize("outcome", ["empty", "match", "error", "partial", "disabled", "denied"])
def test_automatic_fallback_after_any_unsuccessful_primary_search(api, monkeypatch, outcome):
    from shelfmark import metadata_providers, release_sources
    from shelfmark.core import search_plan
    from dataclasses import make_dataclass
    req = dict(BOOK, status="approved", provider="test", provider_id="a")
    db = MagicMock()
    db.get_request.return_value = dict(req, status="denied") if outcome == "denied" else req
    users = MagicMock()
    users.get_user.return_value = {"id": 7, "role": "admin"}
    provider = Mock()
    provider.get_book.return_value = SimpleNamespace(
        title="North", authors=["Jane Reader"], series_name=None, series_position=None,
        publish_year=None, cover_url=None, isbn_13=None, isbn_10=None)
    monkeypatch.setattr(metadata_providers, "is_provider_registered", lambda name: True)
    monkeypatch.setattr(metadata_providers, "get_provider_kwargs", lambda name: {})
    monkeypatch.setattr(metadata_providers, "get_provider", lambda name: provider)
    monkeypatch.setattr(request_routes.calibre_library, "find_match", lambda *a: None)
    monkeypatch.setattr(search_plan, "build_release_search_plan", Mock())
    source = Mock()
    source.search.return_value = []
    sources = [{"name": "first", "enabled": outcome != "disabled", "supported_content_types": ["ebook"]}]
    if outcome in ("error", "partial"):
        source.search.side_effect = [TimeoutError(), []]
        if outcome == "partial":
            sources.append(dict(sources[0], name="second"))
    if outcome == "match":
        release = make_dataclass("Release", ["source", "title", "source_id", "extra"])
        source.search.return_value = [release("first", "North", "normal", {})]
    monkeypatch.setattr(release_sources, "list_available_sources", lambda: sources)
    monkeypatch.setattr(release_sources, "get_source", lambda name: source)
    monkeypatch.setattr(release_sources, "get_source_display_name", str)
    monkeypatch.setattr(request_routes, "_release_retries", {})
    queue, update = Mock(return_value=True), Mock()
    monkeypatch.setattr(request_routes, "_queue_next_release", queue)
    monkeypatch.setattr(request_routes, "_set_request_status", update)
    request_routes._auto_download_request(db, users, 8, req)
    assert queue.call_count == int(outcome == "match")
    assert api.call_count == int(outcome in ("empty", "error", "partial"))
    if outcome == "empty":
        assert api.call_args.args[0] == "POST"
        assert "mam" not in str(update.call_args.kwargs).lower()
        assert "mam_review" not in req


def test_partial_results_trigger_fallback_with_incomplete_flag(monkeypatch):
    from shelfmark import release_sources
    from shelfmark.core import search_plan
    source = Mock()
    monkeypatch.setattr(release_sources, "get_source", lambda name: source)
    monkeypatch.setattr(release_sources, "list_available_sources", lambda: [
        {"name": "audiobookbay", "enabled": True, "supported_content_types": ["audiobook"]}])
    monkeypatch.setattr(search_plan, "build_release_search_plan", Mock())
    source.search.return_value = release_sources.IncompleteResults()
    on_miss = Mock()
    request_routes.find_release_candidates(SimpleNamespace(title="North"), "audiobook", set(), "test", on_miss=on_miss)
    on_miss.assert_called_once()
    assert on_miss.call_args.args[1] is True


def test_adapters_distinguish_outages_from_empty_searches(monkeypatch):
    from shelfmark.release_sources import IncompleteResults
    from shelfmark.release_sources.audiobookbay import scraper as abb
    from shelfmark.release_sources.libgen import scraper as libgen
    from shelfmark.release_sources.prowlarr.api import ProwlarrClient
    monkeypatch.setattr(abb.downloader, "html_get_page", Mock(side_effect=TimeoutError))
    monkeypatch.setattr(libgen, "fetch_page", Mock(return_value=None))
    client = ProwlarrClient("https://example.invalid", "test")
    monkeypatch.setattr(client, "_request", Mock(side_effect=TimeoutError))
    assert isinstance(client.search("North"), IncompleteResults)
    assert isinstance(abb.search_audiobookbay("North"), IncompleteResults)
    assert isinstance(libgen.search_libgen("North", ["example"], max_results=5), IncompleteResults)


def test_rate_limit_and_auth_pause_survive_search_cooldown(api, monkeypatch):
    clock = Mock(return_value=100)
    monkeypatch.setattr(mam.time, "monotonic", clock)
    api.return_value.status_code = 429
    api.return_value.headers = {"Retry-After": "7200"}
    owner = mam.account()
    with pytest.raises(mam.TrackerError):
        mam.tracker.search(owner, "North", 14)
    clock.return_value += 7100
    with pytest.raises(mam.TrackerError):
        mam.tracker.search(owner, "South", 14)
    api.assert_called_once()
    clock.return_value += 120
    api.return_value.status_code = 403
    with pytest.raises(mam.TrackerError):
        mam.tracker.search(owner, "West", 14)
    clock.return_value += 86400
    with pytest.raises(mam.TrackerError):
        mam.tracker.search(owner, "East", 14)
    assert api.call_count == 2


def test_duplicate_torrent_and_uncertain_download_are_not_reoffered(app, api):
    owner = mam.account()
    mam.tracker.prepare_review(owner, BOOK, BOOK["admin_note"])
    api.side_effect = requests.Timeout("private-session")
    client = client_for(app)
    response = client.post(DOWNLOAD, json=APPROVAL)
    assert response.status_code == 502 and b"private-session" not in response.data
    other = dict(BOOK, id=9)
    mam.tracker.prepare_review(owner, other, other["admin_note"])
    assert mam.tracker.review_for(owner, other) is None
    assert client.post(DOWNLOAD, json=APPROVAL).status_code == 409
    assert api.call_count == 2


def test_rotation_and_concurrent_requests_fail_closed(app, api):
    owner = mam.account()
    mam.tracker.prepare_review(owner, BOOK, BOOK["admin_note"])
    with mam.tracker.lock:
        with pytest.raises(mam.TrackerError):
            mam.tracker.search(owner, "South", 14)
        with pytest.raises(mam.TrackerError):
            mam.tracker.download(owner, BOOK, "123")
    (mam.CONFIG_DIR / "mam.json").write_text(
        json.dumps({"enabled": True, "admin_user_id": 7, "mam_id": "other-session"}))
    client = client_for(app)
    assert "mam_review" not in client.get("/api/requests").json["requests"][0]
    assert client.post(DOWNLOAD, json=APPROVAL).status_code == 409
    api.assert_called_once()


def test_terminal_setup_checks_admin_and_never_echoes_cookie(api, monkeypatch, capsys):
    import sqlite3
    from scripts import configure_mam

    config = mam.CONFIG_DIR / "mam.json"
    config.unlink()
    with sqlite3.connect(mam.CONFIG_DIR / "users.db") as db:
        db.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, username TEXT, role TEXT)")
        db.executemany("INSERT INTO users VALUES (?, ?, ?)", [(7, "owner", "admin"), (8, "reader", "user")])

    prompt = Mock(return_value="fake-private-cookie-value")
    monkeypatch.setattr(configure_mam.getpass, "getpass", prompt)
    monkeypatch.setattr("builtins.input", lambda _: "reader")
    with pytest.raises(SystemExit):
        configure_mam.main()
    prompt.assert_not_called()
    assert not config.exists()

    monkeypatch.setattr("builtins.input", lambda _: "owner")
    configure_mam.main()
    assert config.stat().st_mode & 0o777 == 0o600
    assert mam.account() == mam.Account(7, prompt.return_value)
    output = capsys.readouterr()
    assert prompt.return_value not in output.out + output.err
    api.assert_not_called()

    prompt.return_value = "bad; another=value"
    with pytest.raises(SystemExit):
        configure_mam.main()
    assert mam.account().token == "fake-private-cookie-value"


@pytest.mark.parametrize("incomplete,review,heading", [
    (True, None, "Search Incomplete"),
    (True, {"hits": []}, "Search Incomplete"),
    (False, {"hits": []}, "No Sources Found"),
    (True, {"hits": [], "error": "private-session"}, "Secondary Search Failed"),
    (True, {"hits": [ROW]}, "Approval Required"),
])
def test_one_linked_search_alert(api, monkeypatch, incomplete, review, heading):
    import urllib.parse
    from shelfmark.core import config, pushover_notifications as push

    db, users = Mock(), Mock()
    db.get_request.return_value = db.update_request_status.return_value = dict(BOOK, user_id=2)
    users.get_user.return_value = {"username": "reader"}
    monkeypatch.setattr(request_routes, "_broadcast_request_update", Mock())
    monkeypatch.setattr(request_routes, "_send_group_status_notifications", Mock())
    monkeypatch.setattr(mam.tracker, "review_for", Mock(return_value=review))
    monkeypatch.setattr(push, "_is_enabled", lambda: True)
    monkeypatch.setattr(push, "_get_credentials", lambda: ("user", "token"))
    monkeypatch.setattr(config, "config", {"PUBLIC_URL": "https://books.example/portal/"})
    send = MagicMock()
    monkeypatch.setattr(push.urllib.request, "urlopen", send)
    request_routes._set_request_status(db, users, 8, "failed", admin_note="No release",
                                       search_failed=True, search_incomplete=incomplete)
    send.assert_called_once()
    payload = urllib.parse.parse_qs(send.call_args.args[0].data.decode())
    assert payload["title"] == [heading]
    assert payload["url"] == ["https://books.example/portal/?request=8"]
    assert all(x in payload["message"][0] for x in ("North", "Jane Reader", "reader"))
    assert "private-session" not in str(payload) and "PRIVATE-HASH" not in str(payload)
    assert "search_incomplete" not in db.update_request_status.call_args.kwargs
