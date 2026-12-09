"""Audiobookshelf library client with in-memory cache for duplicate detection."""

import difflib
import re
import threading
import time
from pathlib import Path, PurePosixPath
from typing import Any, Optional

import requests as http_requests

from shelfmark.core.config import config
from shelfmark.core.logger import setup_logger

logger = setup_logger(__name__)

_REFRESH_INTERVAL = 3600  # 1 hour
_TITLE_STOP_WORDS = {"a", "an", "and", "of", "the"}
_BENIGN_SUFFIX_TOKENS = {
    "adaptation",
    "audio",
    "audiobook",
    "book",
    "dramatized",
    "dramatised",
    "edition",
    "enhanced",
    "novel",
    "unabridged",
}


def _normalize(s: str) -> str:
    """Lowercase and strip punctuation for fuzzy comparison."""
    return re.sub(r'[^\w\s]', '', s.lower()).strip()


def _title_tokens(s: str) -> list[str]:
    """Split a title into normalized tokens, dropping common filler words."""
    return [token for token in _normalize(s).split() if token and token not in _TITLE_STOP_WORDS]


def _is_boundary_prefix_match(query_title: str, item_title: str) -> bool:
    """Return True when the item only adds benign suffix tokens to the query title."""
    norm_query = _normalize(query_title)
    norm_item = _normalize(item_title)
    if not norm_query or not norm_item:
        return False
    if norm_query == norm_item:
        return True
    if not norm_item.startswith(f"{norm_query} "):
        return False

    suffix_tokens = [
        token for token in norm_item[len(norm_query):].strip().split()
        if token and token not in _TITLE_STOP_WORDS
    ]
    return bool(suffix_tokens) and set(suffix_tokens) <= _BENIGN_SUFFIX_TOKENS


def _titles_match(query_title: str, item_title: str) -> bool:
    """Return True when two titles are close enough to represent the same work."""
    norm_query = _normalize(query_title)
    norm_item = _normalize(item_title)
    if not norm_query or not norm_item:
        return False

    if _is_boundary_prefix_match(query_title, item_title):
        return True

    query_tokens = set(_title_tokens(query_title))
    item_tokens = set(_title_tokens(item_title))
    if query_tokens and item_tokens:
        if query_tokens == item_tokens:
            return True

    # Allow small typos only when the titles have the same token structure.
    if len(_normalize(query_title).split()) == len(_normalize(item_title).split()):
        return difflib.SequenceMatcher(None, norm_query, norm_item).ratio() >= 0.92

    return False


def _titles_without_series(item_title: str, series: str) -> list[str]:
    """The title, plus the title without a leading series name.

    ABS item "Riley Thorn and the Dead Guy Next Door" (series "Riley Thorn #1") is the
    book a provider calls "The Dead Guy Next Door".
    """
    titles = [item_title]
    norm_title = _normalize(item_title)
    for name in series.split(','):
        name = _normalize(re.sub(r'\s*#\s*[\d.]+\s*$', '', name))
        match = name and re.match(rf'{re.escape(name)}\s+(?:and|in)\s+(.+)', norm_title)
        if match:
            titles.append(match.group(1))
    return titles


def item_matches(title: str, author: str, item: dict[str, Any]) -> bool:
    """True when an ABS item ({'title','author','series'}) is the book title+author describe."""
    if not any(_titles_match(title, t) for t in _titles_without_series(item.get('title', ''), item.get('series', ''))):
        return False
    norm_author = _normalize(author or '')
    # ABS often lists the narrator too ("Therese Plummer/Eowyn Ivey"), so match any name.
    item_authors = [_normalize(a) for a in re.split(r'[/,;&]', item.get('author', '') or '') if a.strip()]
    return (not norm_author or not item_authors
            or any(difflib.SequenceMatcher(None, norm_author, a).ratio() >= 0.70 for a in item_authors))


class ABSClient:
    """Audiobookshelf API client with in-memory library cache."""

    def __init__(self) -> None:
        self._cache: list[dict[str, Any]] = []
        self._cache_lock = threading.Lock()
        self._refresh_thread: Optional[threading.Thread] = None

    def is_configured(self) -> bool:
        """Return True if both URL and API token are set."""
        url = config.get('AUDIOBOOK_LIBRARY_URL', '') or ''
        token = config.get('ABS_API_TOKEN', '') or ''
        return bool(url.strip() and token.strip())

    def _get_credentials(self) -> tuple[Optional[str], Optional[str]]:
        url = (config.get('AUDIOBOOK_LIBRARY_URL', '') or '').rstrip('/')
        token = config.get('ABS_API_TOKEN', '') or ''
        return (url or None, token or None)

    def refresh(self) -> int:
        """Fetch all audiobook items from ABS and update the cache. Returns item count."""
        url, token = self._get_credentials()
        if not url or not token:
            return 0

        headers = {'Authorization': f'Bearer {token}'}
        try:
            resp = http_requests.get(f'{url}/api/libraries', headers=headers, timeout=10)
            resp.raise_for_status()
            libraries = resp.json().get('libraries', [])

            items: list[dict[str, Any]] = []
            for lib in libraries:
                if lib.get('mediaType') != 'book':
                    continue
                lib_id = lib['id']
                resp = http_requests.get(
                    f'{url}/api/libraries/{lib_id}/items',
                    headers=headers,
                    params={'minified': 1, 'limit': 0},  # limit=0 disables pagination in the ABS API
                    timeout=30,
                )
                resp.raise_for_status()
                for item in resp.json().get('results', []):
                    meta = (item.get('media') or {}).get('metadata') or {}
                    title = meta.get('title') or ''
                    author = meta.get('authorName') or ''
                    if title:
                        items.append({
                            'id': item.get('id', ''),
                            'title': title,
                            'author': author,
                            'series': meta.get('seriesName') or '',  # "Riley Thorn #1, Other #2"
                            'path': item.get('path') or '',
                            'cover': f"{url}/api/items/{item.get('id', '')}/cover",  # no token
                        })

            with self._cache_lock:
                self._cache = items
            logger.info("ABS cache refreshed: %d items", len(items))
            return len(items)

        except Exception as exc:
            logger.warning("Failed to refresh ABS library cache: %s", exc)
            return 0

    def scan_libraries(self) -> bool:
        """Ask ABS to rescan every book library. ABS scans in the background."""
        url, token = self._get_credentials()
        if not url or not token:
            return False

        headers = {'Authorization': f'Bearer {token}'}
        try:
            resp = http_requests.get(f'{url}/api/libraries', headers=headers, timeout=10)
            resp.raise_for_status()
            for lib in resp.json().get('libraries', []):
                if lib.get('mediaType') == 'book':
                    http_requests.post(
                        f"{url}/api/libraries/{lib['id']}/scan", headers=headers, timeout=30
                    ).raise_for_status()
            return True
        except Exception as exc:
            logger.warning("Failed to start ABS library scan: %s", exc)
            return False

    def find_matches(self, title: str, author: str, limit: int = 5) -> list[dict[str, Any]]:
        """Return up to `limit` ABS items fuzzy-matching title+author (empty = none, fail open).

        Note: if ABS was previously configured and the cache was populated, then
        the API token is later removed, this method will continue returning matches
        from the stale in-memory cache until the process restarts. This is intentional
        fail-open behavior — it is preferable to allow a duplicate request through
        than to block all requests because credentials are temporarily missing.
        """
        with self._cache_lock:
            cache = list(self._cache)

        if not cache:
            if not self.is_configured():
                return []
            self.refresh()
            with self._cache_lock:
                cache = list(self._cache)

        found: list[dict[str, Any]] = []
        for item in cache:
            if item_matches(title, author, item):
                found.append(item)
                if len(found) >= limit:
                    break

        return found

    def get_cached_item(self, item_id: str) -> Optional[dict[str, Any]]:
        """Cache entry ({'id','title','author',...}) for item_id; falls back to ABS; None if gone."""
        with self._cache_lock:
            hit = next((i for i in self._cache if i.get('id') == item_id), None)
        if hit:
            return hit
        item = self.get_item(item_id)
        if not item:
            return None
        meta = (item.get('media') or {}).get('metadata') or {}
        return {
            'id': item_id,
            'title': meta.get('title') or '',
            'author': meta.get('authorName') or '',
            'series': meta.get('seriesName') or '',
            'path': item.get('path') or '',
        }

    def find_match(self, title: str, author: str) -> Optional[dict[str, Any]]:
        """First of find_matches, or None."""
        return next(iter(self.find_matches(title, author, limit=1)), None)

    def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        url, token = self._get_credentials()
        if not url or not token:
            raise RuntimeError("Audiobookshelf is not configured")
        return getattr(http_requests, method.lower())(
            f'{url}{path}', headers={'Authorization': f'Bearer {token}'}, timeout=30, **kwargs
        )

    def get_item(self, item_id: str) -> Optional[dict[str, Any]]:
        """Expanded ABS item, or None when it no longer exists."""
        resp = self._request('GET', f'/api/items/{item_id}', params={'expanded': 1})
        if resp.status_code == 404:
            return None
        resp.raise_for_status()
        return resp.json()

    def set_cover_url(self, item_id: str, url: str) -> None:
        self._request('POST', f'/api/items/{item_id}/cover', json={'url': url}).raise_for_status()

    def set_cover_path(self, item_id: str, path: str) -> None:
        self._request('PATCH', f'/api/items/{item_id}/cover', json={'cover': path}).raise_for_status()

    def match_item(
        self,
        item_id: str,
        title: str,
        author: str,
        override_details: bool = True,
        override_cover: bool = True,
    ) -> bool:
        resp = self._request('POST', f'/api/items/{item_id}/match', json={
            'title': title,
            'author': author,
            'overrideCover': override_cover,
            'overrideDetails': override_details,
        })
        resp.raise_for_status()
        try:
            body = resp.json()
        except Exception:
            return True
        if isinstance(body, dict) and 'updated' in body:
            return bool(body['updated'])
        return True

    def update_metadata(self, item_id: str, metadata: dict[str, Any]) -> None:
        self._request('PATCH', f'/api/items/{item_id}/media', json={'metadata': metadata}).raise_for_status()

    def start_background_refresh(self) -> None:
        """Start a daemon thread that refreshes the cache every hour."""
        if self._refresh_thread and self._refresh_thread.is_alive():
            return

        def _loop() -> None:
            self.refresh()
            while True:
                time.sleep(_REFRESH_INTERVAL)
                self.refresh()

        self._refresh_thread = threading.Thread(
            target=_loop, daemon=True, name='abs-cache-refresh'
        )
        self._refresh_thread.start()


def _mapping_for(abs_path: str) -> Optional[tuple[str, str]]:
    """First "abs=local" line of ABS_PATH_MAPPINGS whose ABS folder contains abs_path."""
    if '..' in PurePosixPath(abs_path).parts:
        return None
    for line in (config.get('ABS_PATH_MAPPINGS', '') or '').splitlines():
        abs_prefix, sep, local_prefix = (part.strip() for part in line.partition('='))
        abs_prefix, local_prefix = abs_prefix.rstrip('/'), local_prefix.rstrip('/')
        if sep and abs_prefix and local_prefix and abs_path.startswith(abs_prefix + '/'):
            return abs_prefix, local_prefix
    return None


def local_path_for(abs_path: str) -> Optional[Path]:
    """Map an ABS item path to the same folder inside Shelfmark; None when unmapped."""
    mapping = _mapping_for(abs_path)
    return Path(mapping[1] + abs_path[len(mapping[0]):]) if mapping else None


def local_root_for(abs_path: str) -> Optional[Path]:
    """The Shelfmark-side library folder that contains abs_path; None when unmapped."""
    mapping = _mapping_for(abs_path)
    return Path(mapping[1]) if mapping else None


# Module-level singleton
abs_client = ABSClient()
