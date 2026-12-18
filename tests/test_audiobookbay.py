"""AudiobookBay query normalization and detail-URL validation (upstream #1242, #972)."""

from threading import Event
from unittest.mock import MagicMock, patch

from shelfmark.core.config import config
from shelfmark.core.models import DownloadTask
from shelfmark.release_sources.audiobookbay.handler import AudiobookBayHandler
from shelfmark.release_sources.audiobookbay.scraper import _encode_search_query
from shelfmark.release_sources.audiobookbay.utils import normalize_search_punctuation


def test_typographic_punctuation_maps_to_ascii():
    assert normalize_search_punctuation("The Stranger’s Wife — “Part”…") == (
        "The Stranger's Wife - \"Part\"..."
    )


def test_query_encoding_keeps_ampersand_inside_the_search():
    assert _encode_search_query("books 1 & 2", exact_phrase=False) == "books+1+%26+2"
    assert _encode_search_query("a b", exact_phrase=True) == "%22a+b%22"


def _resolve(detail_url):
    statuses = []
    task = DownloadTask(task_id="t", source="audiobookbay", title="X", source_url=detail_url)
    with patch.object(config, "get", side_effect=lambda k, d=None: {"ABB_HOSTNAME": "audiobookbay.lu"}.get(k, d)), patch(
        "shelfmark.release_sources.audiobookbay.handler.scraper.extract_magnet_link",
        return_value="magnet:?xt=urn:btih:abc",
    ) as extract:
        result = AudiobookBayHandler()._resolve_download(task, lambda s, m=None: statuses.append((s, m)))
    return result, statuses, extract


def test_detail_url_on_configured_host_is_resolved():
    result, _, extract = _resolve("https://audiobookbay.lu/abss/some-book/")
    assert result.url == "magnet:?xt=urn:btih:abc"
    extract.assert_called_once()


def test_detail_url_on_other_host_or_scheme_is_rejected():
    for url in ("https://evil.example/abss/x/", "http://audiobookbay.lu/abss/x/", "file:///etc/passwd"):
        result, statuses, extract = _resolve(url)
        assert result is None, url
        assert statuses[-1] == ("error", "Invalid AudiobookBay details URL")
        extract.assert_not_called()


def test_auto_download_only_keeps_releases_of_the_requested_title():
    from shelfmark.core.request_routes import _release_matches_title

    abb_results = [
        "Black Woods, Blue Sky",
        "The Snow Child",
        "To the Bright Edge of the World",
        "The Snow Child (Unabridged)",
    ]
    assert [t for t in abb_results if _release_matches_title("The Snow Child", t)] == [
        "The Snow Child",
        "The Snow Child (Unabridged)",
    ]
    assert _release_matches_title("The Snow Child: A Novel", "The Snow Child")
    assert not _release_matches_title("Dune", "Dune Messiah")
    assert not _release_matches_title(None, "Dune")


def test_release_must_be_by_one_of_the_books_authors():
    from types import SimpleNamespace
    from shelfmark.core.request_routes import _release_matches_author

    def abb(raw):
        title, _, author = raw.rpartition(" - ")
        return SimpleNamespace(extra={"author": author, "title_raw": raw})

    authors = ["Rebecca Stead", "Wendy Mass"]
    assert not _release_matches_author(authors, abb("The Lost Library - A.M. Dean"))
    assert _release_matches_author(authors, abb("The Lost Library - Rebecca Stead, Wendy Mass"))
    # Narrator last: the author is still in the raw title.
    assert _release_matches_author(["H. D. Carlton"], abb("Haunting Adeline - H.D. Carlton - Teddy Hamilton"))
    assert _release_matches_author(["Kate Quinn"], abb("The Astral Library - ate Quinn"))
    # Nothing to compare against: don't reject.
    assert _release_matches_author(authors, SimpleNamespace(extra={}))
    assert _release_matches_author([], abb("The Lost Library - A.M. Dean"))


def _auto_download_note(releases=None, search_error=False):
    from types import SimpleNamespace
    from shelfmark.core import request_routes

    source = MagicMock()
    if search_error:
        source.search.side_effect = RuntimeError("ABB down")
    else:
        source.search.return_value = [
            SimpleNamespace(title=t, source="audiobookbay", extra={}) for t in (releases or [])
        ]
    book = SimpleNamespace(title="The Snow Child", authors=["Eowyn Ivey"], series_position=None, series_name=None)
    calls = []
    with patch("shelfmark.release_sources.list_available_sources", return_value=[
        {"name": "audiobookbay", "enabled": True, "supported_content_types": ["audiobook"]},
        {"name": "direct_download", "enabled": True, "supported_content_types": ["ebook"]},
    ]), patch("shelfmark.release_sources.get_source", return_value=source), patch(
        "shelfmark.metadata_providers.is_provider_registered", return_value=True
    ), patch("shelfmark.metadata_providers.get_provider_kwargs", return_value={}), patch(
        "shelfmark.metadata_providers.get_provider", return_value=MagicMock(get_book=MagicMock(return_value=book))
    ), patch("shelfmark.core.search_plan.build_release_search_plan"), patch.object(
        request_routes, "_set_request_status", side_effect=lambda *a, **k: calls.append((a[3], k))
    ):
        request_routes._auto_download_request(
            MagicMock(), MagicMock(), 362,
            {"provider": "googlebooks", "provider_id": "x", "content_type": "audiobook"},
        )
    assert calls and calls[-1][0] == "failed"
    return calls[-1][1]["admin_note"]


def test_audiobook_with_no_matching_release_reports_no_automation_resources():
    note = _auto_download_note(releases=["Black Woods, Blue Sky"])
    assert note == "No automation resources found: no AudiobookBay release matches 'The Snow Child'."


def test_audiobook_search_failure_is_not_reported_as_unavailable():
    note = _auto_download_note(search_error=True)
    assert note == "Search failed on AudiobookBay. Try again later."


def test_search_pages_are_fetched_without_the_session_cookie():
    # ABB leaves some new uploads out of search results when PHPSESSID is sent (2026-10-27).
    from shelfmark.release_sources.audiobookbay import scraper

    post = '<div class="post"><div class="postTitle"><h2><a href="/abss/book/">Book - Author</a></h2></div></div>'
    cookies_at_search = []

    def fake_get(url, *, session, **kwargs):
        if "?s=" in url:
            cookies_at_search.append(dict(session.cookies))
        session.cookies.set("PHPSESSID", "abc")  # every ABB response sets one
        return f"<html>{post}</html>", url

    with patch.object(scraper.downloader, "html_get_page", side_effect=fake_get), \
            patch.object(config, "get", side_effect=lambda k, d=None: 0 if k == "ABB_RATE_LIMIT_DELAY" else d):
        results = scraper.search_audiobookbay("book", max_pages=2)

    assert cookies_at_search == [{}, {}]
    assert [r["title"] for r in results] == ["Book - Author", "Book - Author"]


def test_release_subtitle_is_ignored_unless_it_names_another_book():
    from shelfmark.core.request_routes import _release_matches_title

    # ABB titles for "He Who Fights with Monsters" (book 1) on 2026-10-27, author already split off.
    abb_results = [
        "He Who Fights With Monsters, Books 1-12",
        "He Who Fights with Monsters 12",
        "He Who Fights with Monsters 9 [updated]",
        "He Who Fights with Monsters book 3 A LitRPG Adventure",
        "He Who Fights with Monsters - A LitRPG Adventure, Book 1",
        "Doctor Who: The War Doctor Begins: He Who Fights With Monsters",
    ]
    assert [t for t in abb_results if _release_matches_title("He Who Fights with Monsters", t, 1)] == [
        "He Who Fights with Monsters - A LitRPG Adventure, Book 1",
    ]
    assert not _release_matches_title("He Who Fights with Monsters", "He Who Fights with Monsters - Book 5", 1)
    assert _release_matches_title("Sing You Home", "Sing You Home: A Novel")


def test_junk_only_results_fall_through_to_the_next_query():
    from shelfmark.core.search_plan import ReleaseSearchPlan, ReleaseSearchVariant
    from shelfmark.release_sources.audiobookbay import source

    plan = ReleaseSearchPlan(
        languages=None, isbn_candidates=[], author="Jocko Willink", manual_query=None, indexers=None,
        title_variants=[ReleaseSearchVariant(title="Extreme Ownership: How U.S. Navy SEALs Lead and Win", author="Jocko Willink")],
        grouped_title_variants=[],
    )
    hit = {"title": "Extreme Ownership - Jocko Willink", "link": "https://audiobookbay.lu/abss/eo/"}
    queries = []

    def fake_search(query, **_):
        queries.append(query)
        # The full-title queries only find a homepage "Latest" item, which the relevance check drops.
        return [hit] if query == "extreme ownership jocko willink" else [{"title": "SUSPENSE Radio", "link": "x"}]

    settings = {"ABB_HOSTNAME": "audiobookbay.lu", "ABB_PAGE_LIMIT": 1}
    with patch.object(config, "get", side_effect=lambda k, d=None: settings.get(k, d)), patch.object(
        source.scraper, "search_audiobookbay", side_effect=fake_search
    ):
        releases = source.AudiobookBaySource().search(MagicMock(), plan, content_type="audiobook")

    assert queries == [
        "extreme ownership: how u.s. navy seals lead and win jocko willink",
        "extreme ownership: how u.s. navy seals lead and win",
        "extreme ownership jocko willink",
    ]
    assert [r.title for r in releases] == ["Extreme Ownership"]


def test_release_title_led_by_the_series_name_is_the_book():
    from shelfmark.core.request_routes import _release_matches_title

    assert _release_matches_title("The Dead Guy Next Door", "Riley Thorn and the Dead Guy Next Door", 1, "Riley Thorn")
    assert not _release_matches_title("The Dead Guy Next Door", "Riley Thorn and the Blast from the Past", 1, "Riley Thorn")
    assert not _release_matches_title("The Dead Guy Next Door", "Riley Thorn and the Dead Guy Next Door", 1, None)


def test_series_pack_must_hold_the_book_and_be_by_its_author():
    from types import SimpleNamespace
    from shelfmark.core.request_routes import _release_is_series_pack

    book = SimpleNamespace(title="The Dead Guy Next Door", authors=["Lucy Score"], series_name="Riley Thorn", series_position=1)

    def abb(raw):
        title, _, author = raw.rpartition(" - ")
        return SimpleNamespace(title=title, extra={"author": author, "title_raw": raw})

    assert _release_is_series_pack(book, abb("Riley Thorn Series 1 -4 - Lucy Score"))
    assert not _release_is_series_pack(SimpleNamespace(**{**vars(book), "series_position": 5}), abb("Riley Thorn Series 1 -4 - Lucy Score"))
    assert not _release_is_series_pack(book, abb("Riley Thorn Series 1 -4 - Someone Else"))
    # A single other book of the series is not a pack.
    assert not _release_is_series_pack(book, abb("Riley Thorn and the Blast from the Past - Lucy Score"))
    assert not _release_is_series_pack(SimpleNamespace(**{**vars(book), "series_name": None}), abb("Riley Thorn Series 1 -4 - Lucy Score"))


def _run_auto_download(book, results, req_extra=None, owned=None, **kwargs):
    """Run _auto_download_request against canned ABB results; return (queued candidates, status updates, alerts)."""
    from shelfmark.core import request_routes

    source = MagicMock()
    source.search.side_effect = lambda b, plan, **_: results
    captured, statuses, alerts = {}, [], []
    with patch("shelfmark.release_sources.list_available_sources", return_value=[
        {"name": "audiobookbay", "enabled": True, "supported_content_types": ["audiobook"]},
    ]), patch("shelfmark.release_sources.get_source", return_value=source), patch(
        "shelfmark.metadata_providers.is_provider_registered", return_value=True
    ), patch("shelfmark.metadata_providers.get_provider_kwargs", return_value={}), patch(
        "shelfmark.metadata_providers.get_provider", return_value=MagicMock(get_book=MagicMock(return_value=book))
    ), patch("shelfmark.core.search_plan.build_release_search_plan"), patch(
        "dataclasses.asdict", side_effect=lambda r: dict(vars(r))
    ), patch.object(request_routes, "_queue_next_release", side_effect=lambda db, rid: captured.update(
        request_routes._release_retries[rid]) or True
    ), patch.object(request_routes, "_set_request_status", side_effect=lambda db, udb, rid, status, **k: statuses.append((status, k))
    ), patch.object(request_routes, "_notify_admin", side_effect=lambda req, udb, event, heading, note, **_: alerts.append((event, note))
    ), patch.object(request_routes.abs_client, "refresh"), patch.object(
        request_routes.abs_client, "find_match", return_value=owned
    ):
        request_routes._auto_download_request(
            MagicMock(), MagicMock(), 999,
            {"provider": "hardcover", "provider_id": "x", "content_type": "audiobook", **(req_extra or {})},
            **kwargs,
        )
    return [(c["title"], c["series_pack"]) for c in captured.get("candidates", [])], statuses, alerts


def _riley():
    from types import SimpleNamespace

    def rel(raw):
        title, _, author = raw.rpartition(" - ")
        return SimpleNamespace(title=title, source="audiobookbay", source_id=raw, size="2.68 GB",
                               extra={"author": author, "title_raw": raw})

    book = SimpleNamespace(
        title="The Dead Guy Next Door", authors=["Lucy Score"], series_name="Riley Thorn", series_position=1,
        publish_year=None, cover_url=None, isbn_13=None, isbn_10=None,
    )
    return book, rel("Riley Thorn Series 1 -4 - Lucy Score"), rel("Riley Thorn and the Dead Guy Next Door - Lucy Score")


def test_solo_release_wins_over_a_series_pack():
    book, pack, solo = _riley()
    queued, _, alerts = _run_auto_download(book, [pack, solo])
    assert queued == [("Riley Thorn and the Dead Guy Next Door", False)]
    assert alerts == []


def test_unavailable_series_packs_are_not_offered(monkeypatch):
    from shelfmark.core import request_routes

    book, pack, _ = _riley()
    monkeypatch.setattr(request_routes, "_failed_release_ids", {999: {pack.source_id}})
    queued, _, alerts = _run_auto_download(book, [pack])
    assert not queued and not alerts
    monkeypatch.setattr(request_routes, "_failed_release_ids", {})
    pack.seeders = 0
    queued, _, alerts = _run_auto_download(book, [pack])
    assert not queued and not alerts


def test_series_pack_waits_for_the_admin():
    book, pack, _ = _riley()
    queued, statuses, alerts = _run_auto_download(book, [pack])
    assert queued == []
    assert statuses[-1] == ("failed", {
        "admin_note": "Not available on its own. Series pack available: 'Riley Thorn Series 1 -4' (2.68 GB)",
        "series_pack_offer": "Riley Thorn Series 1 -4",
    })
    assert [a[0] for a in alerts] == ["series_pack"]

    # Once the admin accepts, the pack is queued with one folder per book.
    queued, _, _ = _run_auto_download(book, [pack], allow_series_pack=True)
    assert queued == [("Riley Thorn Series 1 -4", True)]


def test_audiobook_already_in_abs_is_not_downloaded():
    book, pack, solo = _riley()
    owned = {"title": "Riley Thorn and the Dead Guy Next Door"}
    queued, statuses, alerts = _run_auto_download(book, [solo], owned=owned)
    assert queued == []
    assert statuses[-1] == ("fulfilled", {"admin_note": "Already in Audiobookshelf as 'Riley Thorn and the Dead Guy Next Door'", "notify_discord": False})
    assert [a[0] for a in alerts] == ["already_exists"]

    # Asking for another version (graphic/dramatized) still downloads.
    queued, _, _ = _run_auto_download(book, [solo], req_extra={"prefer_alternate_version": True}, owned=owned)
    assert queued == [("Riley Thorn and the Dead Guy Next Door", False)]


def test_series_pack_keeps_one_folder_per_book(tmp_path):
    from shelfmark.download.postprocess.transfer import transfer_book_files

    def run(files, name):
        src = tmp_path / name
        for rel in files:
            (src / rel).parent.mkdir(parents=True, exist_ok=True)
            (src / rel).write_bytes(b"x")
        dest = tmp_path / f"{name}-library"
        task = DownloadTask(task_id="t", source="audiobookbay", title="The Dead Guy Next Door", author="Lucy Score",
                            content_type="audiobook", series_name="Riley Thorn", series_pack=True)
        paths, error, _ = transfer_book_files(sorted(src / f for f in files), dest, task, use_hardlink=False,
                                              is_torrent=True, organization_mode="organize")
        assert error is None
        return sorted(str(p.relative_to(dest)) for p in paths)

    assert run(["Pack/1 Dead Guy/01.mp3", "Pack/1 Dead Guy/02.mp3", "Pack/2 Corpse/01.mp3"], "dirs") == [
        "Lucy Score/Riley Thorn/1 Dead Guy/01.mp3",
        "Lucy Score/Riley Thorn/1 Dead Guy/02.mp3",
        "Lucy Score/Riley Thorn/2 Corpse/01.mp3",
    ]
    assert run(["Pack/Book 1.m4b", "Pack/Book 2.m4b"], "flat") == [
        "Lucy Score/Riley Thorn/Book 1/Book 1.m4b",
        "Lucy Score/Riley Thorn/Book 2/Book 2.m4b",
    ]


def test_audiobook_goes_to_a_new_folder_when_the_book_folder_is_taken(tmp_path, monkeypatch):
    from shelfmark.download.postprocess import transfer

    monkeypatch.setattr(transfer, "get_template", lambda *_: "{Author}/{Title}/{Title}{ - Part }{PartNumber}")
    existing = tmp_path / "lib" / "Lucy Score" / "Riley Thorn and the Dead Guy Next Door"
    existing.mkdir(parents=True)
    (existing / "Riley Thorn and the Dead Guy Next Door - 01.mp3").write_bytes(b"old")
    src = tmp_path / "dl" / "Lucy Score - Riley Thorn and the Dead Guy Next Door.mp3"
    src.parent.mkdir()
    src.write_bytes(b"new")
    task = DownloadTask(task_id="t", source="audiobookbay", title="Riley Thorn and the Dead Guy Next Door",
                        author="Lucy Score", content_type="audiobook")

    paths, error, _ = transfer.transfer_book_files([src], tmp_path / "lib", task, use_hardlink=False,
                                                   is_torrent=True, organization_mode="organize")

    assert error is None
    assert [str(p.relative_to(tmp_path / "lib")) for p in paths] == [
        "Lucy Score/Riley Thorn and the Dead Guy Next Door (2)/Riley Thorn and the Dead Guy Next Door.mp3"
    ]
    assert sorted(f.name for f in existing.iterdir()) == ["Riley Thorn and the Dead Guy Next Door - 01.mp3"]


def test_fi_fallback_is_opt_in_and_only_runs_after_primary_miss():
    from shelfmark.release_sources.audiobookbay import source

    primary = "audiobookbay.lu"
    settings = {"ABB_HOSTNAME": primary}
    plan = MagicMock(manual_query="Dune")
    hit = {"title": "Dune", "link": "https://audiobookbay.lu/abss/dune/"}
    with patch.object(config, "get", side_effect=settings.get), patch.object(
        source.scraper, "search_audiobookbay", return_value=[]
    ) as search:
        abb = source.AudiobookBaySource()
        assert not abb.search(MagicMock(), plan, content_type="audiobook")
        assert search.call_count == 1
        settings["ABB_FI_FALLBACK"] = True
        search.reset_mock()
        search.side_effect = [[hit], [], [hit]]
        assert abb.search(MagicMock(), plan, content_type="audiobook")
        assert search.call_count == 1
        assert abb.search(MagicMock(), plan, content_type="audiobook")
        assert [c.kwargs["hostname"] for c in search.call_args_list] == [primary, primary, "audiobookbay.fi"]


def test_fi_search_retries_only_certificate_errors_and_keeps_downloads_on_primary():
    import requests
    from shelfmark.release_sources.audiobookbay import scraper

    page = requests.Response()
    page.status_code = 200
    page.url = "https://audiobookbay.fi/?s=dune"
    page._content = b"""
    <div class="post"><div class="postTitle"><h2><a href="/abss/dune/">Dune</a></h2></div>
    <img src="https://evil.example/x"></div>
    <div class="post"><div class="postTitle"><h2><a href="https://evil.example/abss/x/">Dune</a></h2></div></div>
    <div class="post"><div class="postTitle"><h2><a href="/admin/">Dune</a></h2></div></div>"""
    with patch.object(requests.Session, "get", side_effect=[
        requests.exceptions.SSLError("CERTIFICATE_VERIFY_FAILED"), page,
    ]) as get, patch.object(scraper.downloader.network, "ensure_public_destination"):
        results = scraper.search_audiobookbay("dune", hostname="audiobookbay.fi", detail_host="audiobookbay.lu")
    assert [c.kwargs["verify"] for c in get.call_args_list] == [True, False]
    assert all(c.kwargs["allow_redirects"] is False for c in get.call_args_list)
    assert [r["link"] for r in results] == ["https://audiobookbay.lu/abss/dune/"]
    assert results[0]["cover"] is None


def test_fi_search_does_not_retry_timeouts_other_tls_errors_or_redirects():
    import requests
    from shelfmark.release_sources import IncompleteResults
    from shelfmark.release_sources.audiobookbay import scraper

    redirect = requests.Response()
    redirect.status_code = 302
    redirect.headers["Location"] = "https://example.org/"
    for outcome in [requests.Timeout(), requests.exceptions.SSLError("TLS handshake failed"), redirect]:
        with patch.object(requests.Session, "get", side_effect=[outcome]) as get, patch.object(
            scraper.downloader.network, "ensure_public_destination"
        ):
            results = scraper.search_audiobookbay("dune", hostname="audiobookbay.fi", detail_host="audiobookbay.lu")
        assert isinstance(results, IncompleteResults)
        get.assert_called_once()
        assert get.call_args.kwargs["verify"] is True
        assert get.call_args.kwargs["allow_redirects"] is False


def test_fi_exception_rejects_other_origins_and_non_search_urls():
    import pytest
    import requests
    from shelfmark.release_sources.audiobookbay.scraper import _FiSearchSession

    with _FiSearchSession() as session, patch.object(requests.Session, "get") as get:
        for url in (
            "https://audiobookbay.fi.example/?s=dune", "https://audiobookbay.fi@evil.example/?s=dune",
            "http://audiobookbay.fi/?s=dune", "https://audiobookbay.fi:8443/?s=dune",
            "https://audiobookbay.fi/abss/dune/",
        ):
            with pytest.raises(ValueError):
                session.get(url)
        get.assert_not_called()
