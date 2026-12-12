"""Private MyAnonamouse fallback. Never register this with source fan-out or retry loops."""

import hashlib
import html
import json
import os
import re
import threading
import time
from dataclasses import dataclass, field
from email.utils import parsedate_to_datetime

import requests

from shelfmark.config.env import CONFIG_DIR, RELEASE_VERSION
from shelfmark.core.cache import CacheService

_ORIGIN = "https://www.myanonamouse.net"
_CATEGORY = {"ebook": 14, "audiobook": 13}


class TrackerError(Exception):
    """Only safe, local messages may reach the admin."""


@dataclass(frozen=True)
class Account:
    admin_id: int
    token: str = field(repr=False)

    @property
    def key(self):
        return hashlib.sha256(f"{self.admin_id}:{self.token}".encode()).hexdigest()


def valid_token(token: object) -> bool:
    return isinstance(token, str) and re.fullmatch(r"[A-Za-z0-9_+=/.-]+", token) is not None


def account() -> Account | None:
    """Keep the API session out of editable settings, debug exports and logs."""
    try:
        with (CONFIG_DIR / "mam.json").open() as f:
            if os.fstat(f.fileno()).st_mode & 0o077:
                return None
            data = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("enabled") is not True:
        return None
    uid, token = data.get("admin_user_id"), data.get("mam_id")
    if type(uid) is not int or uid <= 0:
        return None
    if not valid_token(token):
        return None
    return Account(uid, token)


def _text(value):
    return html.unescape(value).strip() if isinstance(value, str) else ""


def _number(value):
    text = str(value)
    return int(text) if re.fullmatch(r"[0-9]{1,18}", text) else 0


def _parse_results(payload, category):
    if not isinstance(payload, dict):
        raise TrackerError("Unexpected MyAnonamouse response.")
    if str(payload.get("error", "")).startswith("Nothing returned"):
        return []
    rows = payload.get("data")
    if not isinstance(rows, list) or payload.get("error"):
        raise TrackerError("MyAnonamouse rejected the search. Check the session and site rules.")
    hits = {}
    for row in rows[:25]:
        if not isinstance(row, dict) or _number(row.get("main_cat")) != category:
            continue
        tid = _number(row.get("id"))
        title = _text(row.get("title")) or _text(row.get("name"))
        if not tid or not title or ("seeders" in row and not _number(row["seeders"])):
            continue
        authors = row.get("author_info")
        if isinstance(authors, str):
            try:
                authors = json.loads(authors)
            except ValueError:
                authors = {}
        # Only return display fields. Never pass through dl, owner or tracking data.
        hits[tid] = {
            "id": str(tid), "title": title,
            "author": ", ".join(filter(None, map(_text, authors.values()))) if isinstance(authors, dict) else "",
            "formats": _text(row.get("filetypes")) or _text(row.get("filetype")),
            "language": _text(row.get("lang_code")),
            "seeders": _number(row.get("seeders")),
            "size": _number(row.get("size")),
            "vip": str(row.get("vip")).lower() in ("1", "true"),
            "free": str(row.get("free")).lower() in ("1", "true"),
        }
    return list(hits.values())


def _retry_delay(value):
    if isinstance(value, str) and not value.isdigit():
        try:
            return max(3600, parsedate_to_datetime(value).timestamp() - time.time())
        except (TypeError, ValueError, OverflowError):
            pass
    return max(3600, _number(value))


class Tracker:
    """Single-process guard. Reject concurrent work instead of queueing retries."""

    def __init__(self):
        self.lock = threading.Lock()
        self.cache = CacheService(max_size=100)
        self.reviews = CacheService(max_size=250)
        self.claims = CacheService(max_size=250)
        self.next_search = 0
        self.paused_until = 0
        self.rejected = None

    def _check_available(self, owner: Account) -> None:
        if self.rejected == owner.key or time.monotonic() < self.paused_until:
            raise TrackerError("MyAnonamouse paused. Check the session and any rate limits.")

    def _request(self, owner, method, path, **kwargs):
        try:
            with requests.Session() as client:
                client.trust_env = False
                response = client.request(
                    method, _ORIGIN + path, cookies={"mam_id": owner.token},
                    headers={"User-Agent": f"Shelfmark-Requests/{RELEASE_VERSION}"},
                    timeout=12, allow_redirects=False, **kwargs,
                )
        except requests.RequestException:
            raise TrackerError("MyAnonamouse connection failed. No retry was sent.") from None
        if response.status_code == 429:
            self.paused_until = time.monotonic() + _retry_delay(response.headers.get("Retry-After"))
            raise TrackerError("MyAnonamouse rate limit reached. Requests paused.")
        if response.status_code in (401, 403) or 300 <= response.status_code < 400:
            self.rejected = owner.key
            raise TrackerError("MyAnonamouse session rejected. Requests paused.")
        if response.status_code != 200:
            raise TrackerError("MyAnonamouse is unavailable. No retry was sent.")
        return response

    def search(self, owner: Account, text: str, category: int) -> list[dict]:
        key = f"{owner.key}:{category}:{text.casefold()}"
        if not self.lock.acquire(blocking=False):
            raise TrackerError("MyAnonamouse busy. Search skipped.")
        try:
            self._check_available(owner)
            cached = self.cache.get(key)
            if cached is not None:
                return cached
            now = time.monotonic()
            if now < self.next_search:
                raise TrackerError("Search skipped during MyAnonamouse cooldown.")
            self.next_search = now + 60
            response = self._request(
                owner, "POST", "/tor/js/loadSearchJSONbasic.php",
                json={"perpage": 25, "tor": {
                    "text": text, "main_cat": [category], "srchIn": ["title", "author", "narrator"],
                    "searchType": "active", "searchIn": "torrents", "sortType": "default", "startNumber": 0,
                }},
            )
            try:
                hits = _parse_results(response.json(), category)
            except (ValueError, RecursionError, TrackerError):
                self.rejected = owner.key
                raise TrackerError("Unexpected MyAnonamouse response. Requests paused.") from None
            self.cache.set(key, hits, ttl=3600)
            return hits
        finally:
            self.lock.release()

    def download(self, owner: Account, req: dict | None, tid: str) -> bytes | None:
        from shelfmark.download.clients.torrent_utils import bencode_decode

        if not self.lock.acquire(blocking=False):
            raise TrackerError("MyAnonamouse busy. Download skipped.")
        try:
            review = self.review_for(owner, req)
            if not review or not any(hit["id"] == tid for hit in review["hits"]):
                return None
            self._check_available(owner)
            claim = f"{owner.key}:{tid}"
            # Consume before I/O. A timeout may mean the tracker already counted it.
            self.claims.set(claim, True, ttl=86400)
            self.reviews.invalidate(str(req["id"]))
            response = self._request(owner, "GET", "/tor/download.php", params={"tid": tid})
            try:
                torrent, remainder = bencode_decode(response.content)
                if remainder or torrent[b"info"][b"private"] != 1 or not torrent[b"announce"]:
                    raise ValueError
            except (KeyError, IndexError, ValueError, TypeError, RecursionError):
                self.rejected = owner.key
                raise TrackerError("Expected a private torrent. Requests paused.") from None
            return response.content
        finally:
            self.lock.release()

    def prepare_review(self, owner: Account, req: dict, note: str) -> None:
        """Called when primary sources produced no match. No tracker data goes into the shared request."""
        title = req.get("title") or ""
        category = _CATEGORY.get(req.get("content_type"))
        if not title.strip() or not category:
            return
        text = " ".join(f"{title} {req.get('author') or ''}".split())
        try:
            hits = self.search(owner, text, category)
            review = {"hits": hits}
        except TrackerError as exc:
            review = {"hits": [], "error": str(exc)}
        self.reviews.set(str(req["id"]), (owner.key, note, review), ttl=86400)

    def review_for(self, owner: Account, req: dict | None) -> dict | None:
        if (not req or req.get("status") != "failed" or req.get("canonical_request_id") is not None
                or req.get("hidden_from_admin") or req.get("series_pack_offer")):
            return None
        entry = self.reviews.get(str(req["id"]))
        if entry and entry[:2] == (owner.key, req.get("admin_note")):
            review = entry[2]
            if not review["hits"]:
                return review
            try:
                self._check_available(owner)
            except TrackerError as exc:
                return {"hits": [], "error": str(exc)}
            hits = [h for h in review["hits"] if not self.claims.get(f"{owner.key}:{h['id']}")]
            return {"hits": hits} if hits else None
        return None


tracker = Tracker()
