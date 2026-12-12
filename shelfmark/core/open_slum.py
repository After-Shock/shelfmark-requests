"""Advisory mirror health. The dashboard never supplies destinations or credentials."""

from datetime import datetime, timezone
import re
import threading
import time
from urllib.parse import urlsplit

from bs4 import BeautifulSoup
import requests

from shelfmark.core import mirrors
from shelfmark.core.cache import CacheService

_URL = "https://open-slum.org/"
_RANK = {"UP": 0, "PROTECTED": 1, "UNKNOWN": 1, "COLLECTING": 1,
         "DEGRADED": 2, "DOWN": 3, "TIMEOUT": 3}
_lock = threading.Lock()
_snapshot: tuple[datetime, dict[str, str]] | None = None
_retry_at = 0.0
_searches = CacheService(max_size=128)


def record_catalog(host_url: str, *, verified: bool) -> None:
    """Only store the host and parse outcome from normal LibGen searches."""
    host = urlsplit(host_url).hostname
    if host:
        _searches.set(host, verified, ttl=600)


def _fetch() -> str:
    with requests.get(_URL, timeout=(2, 4), stream=True, allow_redirects=False) as response:
        if response.status_code != 200:
            raise ValueError("Dashboard unavailable")
        body = bytearray()
        for chunk in response.iter_content(16384):
            body.extend(chunk)
            if len(body) > 512 * 1024:
                raise ValueError("Unexpected dashboard size")
        return body.decode("utf-8")


def _read():
    global _snapshot, _retry_at
    with _lock:
        now = datetime.now(timezone.utc)
        if time.monotonic() >= _retry_at:
            try:
                soup = BeautifulSoup(_fetch(), "html.parser")
                footer = soup.select_one(".footer")
                stamp = re.search(r"Generated at (\S+)", footer.get_text() if footer else "")
                if not stamp:
                    raise ValueError("Missing timestamp")
                generated = datetime.fromisoformat(stamp[1])
                if not generated.tzinfo or not -300 <= (now - generated).total_seconds() <= 3600:
                    raise ValueError("Invalid timestamp")
                statuses = {}
                for row in soup.select("li.domain-item-dense"):
                    link, badge = row.select_one("a.domain-link[href]"), row.select_one(".status-badge")
                    if link and badge:
                        host = urlsplit(link["href"]).hostname
                        state = badge.get_text(strip=True).upper()
                        if host and state in _RANK:
                            statuses[host] = state
                if not statuses:
                    raise ValueError("No domain statuses")
                _snapshot = generated, statuses
                _retry_at = time.monotonic() + 600
            except (requests.RequestException, ValueError):
                _retry_at = time.monotonic() + 120
        if _snapshot and (now - _snapshot[0]).total_seconds() <= 3600:
            return _snapshot
        return None


def order(urls: list[str], *, enabled: bool) -> list[str]:
    """Stable sort only the supplied mirrors. Unlisted hosts stay tied with protected ones."""
    if not enabled or len(urls) < 2:
        return urls
    data = _read()
    if not data:
        return urls

    def priority(url: str) -> tuple[int, int]:
        host = urlsplit(url).hostname or ""
        local = _searches.get(host)
        return ({True: 0, None: 1, False: 2}[local], _RANK[data[1].get(host, "UNKNOWN")])

    return sorted(urls, key=priority)


def report() -> dict:
    data = _read()
    if not data:
        return {"success": False, "message": "No recent OpenSLUM report. Mirror order is unchanged."}
    generated, statuses = data
    groups = {
        "Anna’s Archive": mirrors.get_aa_mirrors(),
        "Library Genesis": mirrors.get_libgen_mirrors(),
        "Z-Library": mirrors.get_zlib_mirrors(),
        "Welib": mirrors.get_welib_mirrors(),
        "Manual catalogs": ["https://library.memoryoftheworld.org", "https://randombook.org", "https://www.gutenberg.org"],
    }
    rows = []
    for group, urls in groups.items():
        for host in dict.fromkeys(urlsplit(url).hostname for url in urls):
            if host:
                row = {"group": group, "host": host, "status": statuses.get(host, "UNLISTED")}
                if group == "Library Genesis":
                    local = _searches.get(host)
                    if local is not None:
                        row["local"] = "Catalog verified" if local else "No catalog"
                rows.append(row)
    return {"success": True, "message": generated.astimezone(timezone.utc).strftime("OpenSLUM · %Y-%m-%d %H:%M UTC"),
            "mirrorStatus": rows}
