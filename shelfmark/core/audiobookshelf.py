"""Audiobookshelf library client with in-memory cache for duplicate detection."""

import hashlib
import threading
import time
from pathlib import Path, PurePosixPath
from typing import Any, Optional

import requests as http_requests

from shelfmark.core.config import config
from shelfmark.core.logger import setup_logger
from shelfmark.core.text_matching import (  # noqa: F401 (re-exported for callers/tests)
    TitleIndex,
    _is_boundary_prefix_match,
    _normalize,
    _title_tokens,
    _titles_match,
    _titles_without_series,
    item_matches,
)

logger = setup_logger(__name__)

_REFRESH_INTERVAL = 3600  # 1 hour


class ABSClient:
    """Audiobookshelf API client with in-memory library cache."""

    def __init__(self) -> None:
        self._cache: list[dict[str, Any]] = []
        self._title_index: tuple[list[dict[str, Any]], TitleIndex] | None = None
        self._cache_lock = threading.Lock()
        self._refresh_lock = threading.Lock()
        self._origin: tuple[str, bytes] | None = None
        self._libraries: dict[str, tuple[str | None, list[dict[str, Any]]]] = {}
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
        """Revalidate each library, publishing a complete snapshot only after all succeed."""
        # Readers can keep using the last snapshot while a refresh is in flight.
        with self._refresh_lock:
            return self._refresh()

    def _refresh(self) -> int:
        url, token = self._get_credentials()
        if not url or not token:
            return 0

        headers = {'Authorization': f'Bearer {token}'}
        try:
            resp = http_requests.get(f'{url}/api/libraries', headers=headers, timeout=10)
            resp.raise_for_status()
            libraries = resp.json().get('libraries', [])

            origin = (url, hashlib.sha256(token.encode()).digest())
            previous = self._libraries if origin == self._origin else {}
            current = {}
            for lib in libraries:
                if lib.get('mediaType') != 'book':
                    continue
                lib_id = lib['id']
                tag = previous[lib_id][0] if lib_id in previous else None
                item_headers = {**headers, 'If-None-Match': tag} if tag else headers
                resp = http_requests.get(
                    f'{url}/api/libraries/{lib_id}/items',
                    headers=item_headers,
                    params={'minified': 1, 'limit': 0},  # limit=0 disables pagination in the ABS API
                    timeout=30,
                )
                resp.raise_for_status()
                if resp.status_code == 304 and tag:
                    current[lib_id] = previous[lib_id]
                    continue
                items: list[dict[str, Any]] = []
                for item in resp.json()['results']:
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

                current[lib_id] = (resp.headers.get('ETag'), items)

            # Preserve order and the cache identity used by matching indexes on a 304.
            if (origin != self._origin or list(current) != list(previous)
                    or any(value is not previous[key] for key, value in current.items())):
                snapshot = [item for _, group in current.values() for item in group]
                with self._cache_lock:
                    self._cache = snapshot
                self._origin = origin
                self._libraries = current
            logger.info("ABS cache refreshed: %d items", len(self._cache))
            return len(self._cache)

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
            empty = not self._cache

        if empty:
            if not self.is_configured():
                return []
            self.refresh()

        # Refresh replaces the list wholesale. Keep the index and its snapshot
        # together so matching can safely continue after releasing the lock.
        with self._cache_lock:
            cache = self._cache
            if self._title_index is None or self._title_index[0] is not cache:
                index = TitleIndex()
                for position, item in enumerate(cache):
                    for variant in _titles_without_series(item.get("title", ""), item.get("series", "")):
                        index.add(position, variant)
                self._title_index = (cache, index)
            index = self._title_index[1]

        found: list[dict[str, Any]] = []
        for position in index.candidates(title):
            item = cache[position]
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
