"""Credential and link redaction utilities for logs and API responses.

This module imports nothing from the rest of the app so the logger can depend on it.
"""

from __future__ import annotations

import re
from urllib.parse import urlparse, urlunparse

# Query parameters that carry tracker/indexer credentials.
_SECRET_QUERY_PARAM_PATTERN = re.compile(
    r"(?<=[?&;])"
    r"([a-z0-9_-]*api[_-]?key|api|apitoken|access_token|token|passkey|authkey|rsskey"
    r"|torrent_pass|auth|key|password|passwd|pwd|pass|secret|sid|uid)"
    r"=[^&\s#'\"<>;:,)\]]+",
    re.IGNORECASE,
)

# Credentials in a URL's userinfo (e.g. socks5://user:pass@host:port).
_URL_USERINFO_PATTERN = re.compile(r"(://)[^/?#@\s'\"<>]+@")

# Path segments that name a secret (e.g. /rss/<passkey>).
_SECRET_PATH_SEGMENT_PATTERN = re.compile(
    r"(?<=/)((?:passkey|apikey|api[_-]key|rsskey|authkey|token|secret|rss|torznab)/)"
    r"[A-Za-z0-9_.~-]{16,}",
    re.IGNORECASE,
)

_CHAT_SERVICE_TOKEN_PATTERNS = (
    # https://api.telegram.org/bot<id>:<token>/sendMessage
    re.compile(r"(/bot)\d+:[A-Za-z0-9_-]{20,}"),
    # https://discord.com/api/webhooks/<id>/<token>
    re.compile(r"(/webhooks/\d+/)[A-Za-z0-9_-]{20,}"),
    # https://hooks.slack.com/services/T000/B000/<token>
    re.compile(r"(/services/[A-Z0-9]+/[A-Z0-9]+/)[A-Za-z0-9]{16,}"),
)

_LINK_IN_TEXT_PATTERN = re.compile(
    r"https?://[^\s'\"<>)\]]+|(?<=url: )/[^\s'\"<>)\]]*",
    re.IGNORECASE,
)
_REMOVED_LINK = "(link removed)"


def redact_secrets(text: str) -> str:
    """Mask credentials in text while keeping the rest of any URL readable."""
    text = _SECRET_QUERY_PARAM_PATTERN.sub(r"\1=(removed)", text)
    text = _URL_USERINFO_PATTERN.sub(r"\1(removed)@", text)
    text = _SECRET_PATH_SEGMENT_PATTERN.sub(r"\1(removed)", text)
    for pattern in _CHAT_SERVICE_TOKEN_PATTERNS:
        text = pattern.sub(r"\1(removed)", text)
    return text


def safe_url(url: str, *, limit: int = 120) -> str:
    """Return a log-safe URL with query string and fragment stripped."""
    parsed = urlparse(url)
    if not parsed.scheme or not parsed.netloc:
        return f"<unparsed url: {type(url).__name__}>"
    safe = urlunparse(parsed._replace(query="", fragment=""))
    return safe[:limit]


def _link_without_query(link: str) -> str:
    if link.startswith("/"):
        return link.split("?", 1)[0].split("#", 1)[0]
    return safe_url(link)


def redact_urls_in_text(text: str) -> str:
    """Scrub credential-bearing query strings out of URLs in free-form text."""
    return _LINK_IN_TEXT_PATTERN.sub(lambda match: _link_without_query(match.group(0)), text)


def strip_links(text: str) -> str:
    """Replace every link in text with a placeholder marker."""
    return _LINK_IN_TEXT_PATTERN.sub(_REMOVED_LINK, text)
