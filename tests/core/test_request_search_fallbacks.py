"""Requests that failed with 'Not found' / 'Metadata lookup failed' for fixable reasons."""

from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch

import pytest

from shelfmark.core.search_plan import (
    ReleaseSearchPlan,
    ReleaseSearchVariant,
    _pick_search_title,
)


def test_series_suffix_is_dropped_from_search_title():
    def title(t):
        return _pick_search_title(SimpleNamespace(search_title=None, title=t))

    assert title("Anathema (The Eating Woods, #1)") == "Anathema"
    assert title("Hexes Go Well with Tequila (The Lost Souls Series, Book 1)") == "Hexes Go Well with Tequila"
    assert title("Notes (Annotated)") == "Notes (Annotated)"
    assert title("The Washwoman at the River's End") == "The Washwoman at the River's End"
    assert title("Land: A Novel") == "Land"
    assert title("The Inmate: A gripping psychological thriller") == "The Inmate"
    assert title("Lilac Girls (A Novel)") == "Lilac Girls"
    assert title("Star Wars: Thrawn") == "Star Wars: Thrawn"
    assert title("A Novel Approach") == "A Novel Approach"


def test_metadata_backfill_falls_back_when_configured_provider_is_down():
    from shelfmark.core import request_routes

    google = MagicMock()
    google.name = "googlebooks"
    google.search.return_value = []  # Google Books answering 503
    hardcover = MagicMock()
    hardcover.name = "hardcover"
    hardcover.search.return_value = [SimpleNamespace(provider_id="hc-1", title="Death of a Mortal", authors=["Someone"], publish_date=None)]
    request_db = MagicMock()
    request_db.update_request_metadata.return_value = {"id": 368, "provider": "hardcover", "provider_id": "hc-1"}

    with patch("shelfmark.metadata_providers.get_configured_provider", return_value=google), patch(
        "shelfmark.metadata_providers.get_enabled_providers", return_value=["googlebooks", "hardcover"]
    ), patch("shelfmark.metadata_providers.get_provider", return_value=hardcover), patch(
        "shelfmark.metadata_providers.get_provider_kwargs", return_value={}
    ):
        result = request_routes._backfill_missing_metadata(
            request_db, 368, {"title": "Death of a Mortal", "author": "Someone", "content_type": "ebook"}
        )

    assert result["provider"] == "hardcover"
    assert request_db.update_request_metadata.call_args.kwargs["provider_id"] == "hc-1"


def test_direct_download_falls_back_to_isbn_when_title_search_is_empty():
    from shelfmark.release_sources import direct_download as dd

    plan = ReleaseSearchPlan(
        languages=None,
        isbn_candidates=["9780000000001"],
        author="Keri Lake",
        title_variants=[],
        grouped_title_variants=[ReleaseSearchVariant(title="Anathema", author="Keri Lake")],
    )
    queries = []

    def fake_search(query, filters):
        queries.append(query)
        return ["hit"] if query == "9780000000001" else []

    with patch.object(dd, "search_books", side_effect=fake_search), patch.object(
        dd, "_book_info_to_release", side_effect=lambda bi: bi
    ):
        releases = dd.DirectDownloadSource().search(MagicMock(), plan, expand_search=True)

    assert queries == ["Anathema Keri Lake", "9780000000001"]
    assert releases == ["hit"]


def test_release_title_with_series_suffix_matches():
    from shelfmark.core.request_routes import _release_matches_title

    assert _release_matches_title("The ice beyond", "The Ice Beyond (The Empress of Thorns Book 1)")
    assert not _release_matches_title("The Ice Beyond", "Ice Cold Player (Beyond the Ice Book 1)")


def test_extra_releases_are_not_the_book():
    from shelfmark.core.request_routes import _is_extra_release

    assert _is_extra_release("Glow of the Everflame", "Bonus Chapter for Glow of the Everflame")
    assert _is_extra_release("Dune", "Dune (Sample)")
    assert not _is_extra_release("Glow of the Everflame", "Glow of the Everflame")
    assert not _is_extra_release("The Sample", "The Sample")


def test_anna_titles_must_start_with_the_requested_title():
    from shelfmark.core.request_routes import _release_starts_with_title as ok

    # Real Anna's Archive downloads that were the right book.
    for want, got in [
        ("The Book of Azrael", "The Book of Azrael (Gods & Monsters 1)"),
        ("All In", "Full Tilt 2: All In"),
        ("Family of Liars", "We Were Liars 2: Family of Liars"),
        ("Watch Your Back", "Ariana Jones 1: Watch Your Back"),
        ("The Long Game", "The Long Game--A Gay Sports Romance"),
        ("Health Informatics - E-Book", "Health Informatics - An Interprofessional Approach"),
        ("Hexes Go Well with Tequila (The Lost Souls Series, Book 1)", "Hexes Go Well with Tequila"),
        ("The Casting Call", "The Ether Witch: Volume 1: The Casting Call"),
        ("Absolutely Normal Chaos", "Absolutely normal chaos [eBook - NC Kids Digital Library"),
    ]:
        assert ok(want, got), (want, got)
    # Real ones that were the wrong book.
    for want, got in [
        ("We Were Liars", "Family of Liars: The Prequel to We Were Liars"),
        ("The Mysterious Benedict Society", "The Extraordinary Education of Nicholas Benedict (The Mysterious Benedict Society)"),
        ("The Sneaky Chef", "BBQ : healthy and delicious recipes from the sneaky chef"),
        ("Magical Midlife Conclave: Leveling Up, Book 13", "Magical Midlife Invasion (Leveling Up #3)(Paranormal Women's Fiction)"),
    ]:
        assert not ok(want, got), (want, got)


def test_edition_tags_are_stripped_from_request_titles():
    from shelfmark.core.request_routes import _strip_edition_tags as strip

    assert strip("Iron Gold (1 of 2) [Dramatized Adaptation]") == "Iron Gold"
    assert strip("Dark Age, 3 of 3 [Dramatized Adaptation]: Red Rising 5") == "Dark Age: Red Rising 5"
    assert strip("Catch-22") == "Catch-22"
    assert strip("One of Us Is Lying") == "One of Us Is Lying"


def test_backfill_keeps_searching_after_unrelated_results():
    from shelfmark.core import request_routes as routes
    from shelfmark import metadata_providers as mp

    primary, fallback = MagicMock(), MagicMock()
    primary.name, fallback.name = "hardcover", "openlibrary"
    primary.search.return_value = [mp.BookMetadata("hardcover", "1", "Lost Book", authors=["Other Writer"])]
    fallback.search.return_value = [mp.BookMetadata("openlibrary", "2", "Lost Book", authors=["Right Writer"])]
    db = MagicMock()
    with patch.object(mp, "get_configured_provider", return_value=primary), \
            patch.object(mp, "get_enabled_providers", return_value=["openlibrary"]), \
            patch.object(mp, "get_provider", return_value=fallback), \
            patch.object(mp, "get_provider_kwargs", return_value={}):
        routes._backfill_missing_metadata(db, 1, {"title": "Lost Book", "author": "Right Writer"})
    assert [c.args[0].query for c in primary.search.call_args_list] == ["Lost Book Right Writer", "Lost Book"]
    assert db.update_request_metadata.call_args.kwargs["provider_id"] == "2"


def test_unidentified_manual_request_searches_and_alerts_on_miss():
    from shelfmark.core import request_routes as routes

    req = dict(id=495, title="Lost Book", author="Right Writer", is_manual_request=True, status="approved")
    db, users = MagicMock(), MagicMock()
    db.get_request.return_value = req
    db.update_request_status.return_value = dict(req, status="failed")
    with patch.object(routes.calibre_library, "find_match", return_value=None), \
            patch.object(routes, "find_release_candidates", return_value=([], "Not found")) as search, \
            patch.object(routes, "_send_group_status_notifications"), \
            patch.object(routes, "_broadcast_request_update"), \
            patch.object(routes, "_send_pushover") as push:
        routes._auto_download_request(db, users, 495, req)
    book = search.call_args.args[0]
    assert (book.title, book.authors) == ("Lost Book", ["Right Writer"])
    push.assert_called_once_with(db.update_request_status.return_value, users, "Request Needs Manual Action", "Not found")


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



@pytest.mark.parametrize("note", ["Not found", "Search failed on source. Try again later."])
def test_primary_search_failure_sends_one_linked_manual_action_alert(monkeypatch, note):
    import urllib.parse
    from shelfmark.core import config, pushover_notifications as push, request_routes

    db, users = Mock(), Mock()
    db.get_request.return_value = db.update_request_status.return_value = dict(
        id=8, user_id=2, title="North", author="Jane Reader", status="failed")
    users.get_user.return_value = {"username": "reader"}
    monkeypatch.setattr(request_routes, "_broadcast_request_update", Mock())
    monkeypatch.setattr(request_routes, "_send_group_status_notifications", Mock())
    monkeypatch.setattr(push, "_is_enabled", lambda: True)
    monkeypatch.setattr(push, "_get_credentials", lambda: ("user", "token"))
    monkeypatch.setattr(config, "config", {"PUBLIC_URL": "https://books.example/portal/"})
    send = MagicMock()
    monkeypatch.setattr(push.urllib.request, "urlopen", send)
    request_routes._set_request_status(db, users, 8, "failed", admin_note=note, search_failed=True)
    send.assert_called_once()
    payload = urllib.parse.parse_qs(send.call_args.args[0].data.decode())
    assert payload["title"] == ["Request Needs Manual Action"]
    assert payload["url"] == ["https://books.example/portal/?request=8"]
    assert all(x in payload["message"][0] for x in ("North", "Jane Reader", "reader", note))
