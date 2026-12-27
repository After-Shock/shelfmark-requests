"""Tests for the Audiobookshelf library client."""
from unittest.mock import MagicMock, patch
from shelfmark.core.audiobookshelf import ABSClient, _normalize


class TestNormalize:
    def test_lowercases(self):
        assert _normalize("Hello World") == "hello world"

    def test_strips_punctuation(self):
        assert _normalize("Hello, World!") == "hello world"

    def test_handles_empty(self):
        assert _normalize("") == ""


class TestABSClientFindMatch:
    def _client_with_cache(self, items):
        client = ABSClient()
        client._cache = items
        return client

    def test_title_led_by_series_name_matches(self):
        """ABS "Riley Thorn and the Dead Guy Next Door" is the provider's "The Dead Guy Next Door"."""
        client = self._client_with_cache([
            {"id": "1", "title": "Riley Thorn and the Dead Guy Next Door", "author": "Lucy Score", "series": "Riley Thorn #1"},
        ])
        assert client.find_match("The Dead Guy Next Door", "Lucy Score") is not None
        assert client.find_match("The Corpse in the Closet", "Lucy Score") is None

    def test_series_prefix_needs_the_series(self):
        client = self._client_with_cache([
            {"id": "1", "title": "Riley Thorn and the Dead Guy Next Door", "author": "Lucy Score"},
        ])
        assert client.find_match("The Dead Guy Next Door", "Lucy Score") is None

    def test_exact_title_author_match(self):
        client = self._client_with_cache([
            {"id": "1", "title": "The Hobbit", "author": "J.R.R. Tolkien"},
        ])
        match = client.find_match("The Hobbit", "J.R.R. Tolkien")
        assert match is not None
        assert match["title"] == "The Hobbit"

    def test_case_insensitive_match(self):
        client = self._client_with_cache([
            {"id": "1", "title": "the hobbit", "author": "tolkien"},
        ])
        assert client.find_match("The Hobbit", "Tolkien") is not None

    def test_prefix_title_match(self):
        """Query title is a prefix of the stored title (e.g. subtitle in library)."""
        client = self._client_with_cache([
            {"id": "1", "title": "The Hobbit A Novel", "author": "Tolkien"},
        ])
        assert client.find_match("The Hobbit", "Tolkien") is not None

    def test_format_suffix_title_match(self):
        """Format suffixes should still count as the same audiobook."""
        client = self._client_with_cache([
            {"id": "1", "title": "The Hobbit (Dramatised)", "author": "J.R.R. Tolkien"},
        ])
        assert client.find_match("The Hobbit", "J.R.R. Tolkien") is not None

    def test_ratio_fuzzy_title_match(self):
        """Fuzzy match via ratio (not prefix) — e.g. minor typo in title."""
        client = self._client_with_cache([
            {"id": "1", "title": "The Hobbit", "author": "Tolkien"},
        ])
        # "The Hobbitt" vs "The Hobbit": ratio ~0.941, not a prefix match
        assert client.find_match("The Hobbitt", "Tolkien") is not None

    def test_reordered_series_title_match(self):
        """Token-equivalent titles should match even when title/series order differs."""
        client = self._client_with_cache([
            {"id": "1", "title": "Diary of a Wimpy Kid 19 Hot Mess", "author": "Jeff Kinney"},
        ])
        assert client.find_match("Hot Mess: Diary of a Wimpy Kid (19)", "Jeff Kinney") is not None

    def test_no_match_different_book(self):
        client = self._client_with_cache([
            {"id": "1", "title": "Lord of the Rings", "author": "Tolkien"},
        ])
        assert client.find_match("Harry Potter", "Rowling") is None

    def test_no_match_similar_sequel_title(self):
        """Near-neighbor titles should not match just because the strings are similar."""
        client = self._client_with_cache([
            {"id": "1", "title": "The Housemaid's Secret", "author": "Freida McFadden"},
        ])
        assert client.find_match("The Housemaid", "Freida McFadden") is None

    def test_no_match_prefix_to_different_book(self):
        """Prefix-only matches should fail when the suffix changes the work identity."""
        client = self._client_with_cache([
            {"id": "1", "title": "The Housemaid Is Watching", "author": "Freida McFadden"},
        ])
        assert client.find_match("The Housemaid", "Freida McFadden") is None

    def test_matches_author_listed_with_narrator(self):
        client = self._client_with_cache([
            {"id": "1", "title": "The Snow Child", "author": "Therese Plummer/Eowyn Ivey"},
        ])
        assert client.find_match("The Snow Child", "Eowyn Ivey") is not None
        assert client.find_match("The Snow Child", "Someone Else") is None

    def test_no_match_low_author_similarity(self):
        client = self._client_with_cache([
            {"id": "1", "title": "The Hobbit", "author": "Someone Else"},
        ])
        assert client.find_match("The Hobbit", "Tolkien") is None

    def test_empty_cache_returns_none(self):
        client = ABSClient()
        client._cache = []
        with patch.object(client, 'refresh', return_value=0):
            with patch.object(client, 'is_configured', return_value=False):
                result = client.find_match("Any Book", "Any Author")
        assert result is None

    def test_no_author_title_match_only(self):
        """If no author info on either side, title match alone is sufficient."""
        client = self._client_with_cache([
            {"id": "1", "title": "The Hobbit", "author": ""},
        ])
        assert client.find_match("The Hobbit", "") is not None


class TestABSClientRefresh:
    def test_refresh_replaces_search_index_even_for_same_sized_library(self):
        client = ABSClient()
        client._cache = [{"id": "old", "title": "Dune", "author": "Frank Herbert"}]
        assert client.find_match("Dune", "")["id"] == "old"
        libraries = MagicMock()
        libraries.json.return_value = {"libraries": [{"id": "books", "mediaType": "book"}]}
        items = MagicMock()
        items.json.return_value = {"results": [
            {"id": "new", "media": {"metadata": {"title": "The Hobbit", "authorName": "Tolkien"}}},
        ]}
        with patch.object(client, "_get_credentials", return_value=("http://abs", "token")), patch(
            "shelfmark.core.audiobookshelf.http_requests.get", side_effect=[libraries, items]
        ):
            assert client.refresh() == 1
        assert client.find_match("Dune", "") is None
        assert client.find_match("The Hobbit", "Tolkien")["id"] == "new"

    def test_refresh_populates_cache(self):
        client = ABSClient()
        mock_response_libraries = MagicMock()
        mock_response_libraries.json.return_value = {
            "libraries": [{"id": "lib1", "mediaType": "book"}]
        }
        mock_response_items = MagicMock()
        mock_response_items.json.return_value = {
            "results": [
                {"id": "item1", "media": {"metadata": {"title": "The Hobbit", "authorName": "Tolkien"}}}
            ]
        }
        with patch("shelfmark.core.audiobookshelf.http_requests.get") as mock_get:
            mock_get.side_effect = [mock_response_libraries, mock_response_items]
            with patch.object(client, "_get_credentials", return_value=("http://abs:8080", "token123")):
                count = client.refresh()
        assert count == 1
        assert client._cache[0]["title"] == "The Hobbit"

    def test_refresh_skips_non_book_libraries(self):
        client = ABSClient()
        mock_resp = MagicMock()
        mock_resp.json.return_value = {
            "libraries": [
                {"id": "lib1", "mediaType": "music"},
                {"id": "lib2", "mediaType": "podcast"},
            ]
        }
        with patch("shelfmark.core.audiobookshelf.http_requests.get", return_value=mock_resp):
            with patch.object(client, "_get_credentials", return_value=("http://abs:8080", "token")):
                count = client.refresh()
        assert count == 0

    def test_refresh_fails_open_on_error(self):
        client = ABSClient()
        with patch("shelfmark.core.audiobookshelf.http_requests.get", side_effect=Exception("timeout")):
            with patch.object(client, "_get_credentials", return_value=("http://abs:8080", "token")):
                count = client.refresh()
        assert count == 0

    def test_is_configured_false_when_no_token(self):
        client = ABSClient()
        with patch("shelfmark.core.audiobookshelf.config.get", return_value=""):
            assert client.is_configured() is False
