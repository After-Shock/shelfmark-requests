"""Shared utilities for torrent clients."""

import base64
import hashlib
import ipaddress
import re
import socket
from dataclasses import dataclass
from typing import Optional, Tuple
from urllib.parse import ParseResult, parse_qs, urljoin, urlparse

import requests

from shelfmark.core.config import config
from shelfmark.core.logger import setup_logger
from shelfmark.core.utils import normalize_http_url
from shelfmark.download.network import get_ssl_verify

logger = setup_logger(__name__)
_TORRENT_FETCH_MAX_REDIRECTS = 5
_TRUSTED_TORRENT_FETCH_URL_CONFIG_KEYS = ("PROWLARR_URL",)


@dataclass
class TorrentInfo:
    """Parsed information from a torrent URL."""

    info_hash: Optional[str]
    """Lowercase hex info_hash (32 or 40 chars), or None if extraction failed."""

    torrent_data: Optional[bytes]
    """Raw .torrent file content, only populated for .torrent URLs."""

    is_magnet: bool
    """True if the URL was a magnet link."""

    magnet_url: Optional[str] = None
    """The actual magnet URL, if available."""

    def with_info_hash(self, info_hash: Optional[str]) -> "TorrentInfo":
        """Return a copy with the info_hash replaced when provided."""
        if info_hash:
            return TorrentInfo(
                info_hash=info_hash,
                torrent_data=self.torrent_data,
                is_magnet=self.is_magnet,
                magnet_url=self.magnet_url,
            )
        return self


def extract_torrent_info(
    url: str,
    fetch_torrent: bool = True,
    expected_hash: Optional[str] = None,
) -> TorrentInfo:
    """Extract info_hash from magnet link or .torrent URL.

    Notes:
        When the URL points at Prowlarr's proxied download endpoint, it typically
        requires the `X-Api-Key` header. If `PROWLARR_API_KEY` is configured,
        include it for the torrent fetch request.

        Redirects to magnet links are handled explicitly so we can extract a
        hash from the magnet when available.
    """
    is_magnet = url.startswith("magnet:")

    # Try to extract hash from magnet URL
    if is_magnet:
        info_hash = extract_hash_from_magnet(url)
        if not info_hash and expected_hash:
            info_hash = expected_hash
        return TorrentInfo(info_hash=info_hash, torrent_data=None, is_magnet=True, magnet_url=url)

    # Not a magnet - try to fetch and parse the .torrent file
    if not fetch_torrent:
        return TorrentInfo(info_hash=expected_hash, torrent_data=None, is_magnet=False)

    headers: dict[str, str] = {"Accept": "application/x-bittorrent"}
    api_key = str(config.get("PROWLARR_API_KEY", "") or "").strip()
    if api_key:
        headers["X-Api-Key"] = api_key

    def resolve_url(current: str, location: str) -> str:
        if not location:
            return current
        return urljoin(current, location)

    try:
        logger.debug(f"Fetching torrent file from: {url[:80]}...")

        # Follow redirects manually so magnet redirects are captured and every
        # hop is checked against SSRF/origin rules (X-Api-Key only goes to the
        # configured Prowlarr origin).
        current_url = url
        redirects_remaining = _TORRENT_FETCH_MAX_REDIRECTS
        while True:
            trusted = _is_trusted_torrent_fetch_url(current_url)
            _check_torrent_fetch_hop(current_url, trusted=trusted)
            request_headers = dict(headers)
            if not trusted:
                request_headers.pop("X-Api-Key", None)

            resp = requests.get(
                current_url,
                timeout=30,
                allow_redirects=False,
                headers=request_headers,
                verify=get_ssl_verify(current_url),
            )

            if resp.status_code not in (301, 302, 303, 307, 308):
                break

            redirect_url = resolve_url(current_url, resp.headers.get("Location", ""))
            if redirect_url.startswith("magnet:"):
                logger.debug("Download URL redirected to magnet link")
                info_hash = extract_hash_from_magnet(redirect_url)
                if not info_hash and expected_hash:
                    info_hash = expected_hash
                return TorrentInfo(
                    info_hash=info_hash,
                    torrent_data=None,
                    is_magnet=True,
                    magnet_url=redirect_url,
                )

            if not redirect_url or redirect_url == current_url or redirects_remaining <= 0:
                raise ValueError("torrent fetch refused: too many or invalid redirects")
            redirects_remaining -= 1
            logger.debug(f"Following redirect to: {redirect_url[:80]}...")
            current_url = redirect_url

        resp.raise_for_status()
        torrent_data = resp.content

        # Check if response is actually a magnet link (text response)
        # Some indexers return magnet links as plain text instead of redirecting
        if len(torrent_data) < 2000:  # Magnet links are typically short
            try:
                text_content = torrent_data.decode("utf-8", errors="ignore").strip()
                if text_content.startswith("magnet:"):
                    logger.debug("Download URL returned magnet link as response body")
                    info_hash = extract_hash_from_magnet(text_content)
                    if not info_hash and expected_hash:
                        info_hash = expected_hash
                    return TorrentInfo(
                        info_hash=info_hash, torrent_data=None, is_magnet=True, magnet_url=text_content
                    )
            except Exception:
                pass  # Not text, continue with torrent parsing

        info_hash = extract_info_hash_from_torrent(torrent_data) or expected_hash
        if info_hash:
            logger.debug(f"Extracted hash from torrent file: {info_hash}")
        else:
            logger.warning("Could not extract hash from torrent file")
        return TorrentInfo(info_hash=info_hash, torrent_data=torrent_data, is_magnet=False)
    except Exception as e:
        logger.debug(f"Could not fetch torrent file: {e}")
        return TorrentInfo(info_hash=expected_hash, torrent_data=None, is_magnet=False)


def _resolve_host_addresses(host: str) -> list[str]:
    """Resolve a host with the system resolver; raises OSError when it does not resolve."""
    return [str(info[4][0]) for info in socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)]


def _is_public_address(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%", 1)[0])
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return ip.is_global


def _check_torrent_fetch_hop(url: str, *, trusted: bool) -> None:
    """Refuse a fetch hop that is not http(s) or resolves to a non-public address.

    The configured Prowlarr origin is exempt because it commonly lives on the LAN.
    """
    parsed = urlparse(url)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
        raise ValueError("torrent fetch refused: URL is not http or https")
    if trusted:
        return
    addresses = _resolve_host_addresses(parsed.hostname)
    if not addresses or not all(_is_public_address(address) for address in addresses):
        raise ValueError("torrent fetch refused: address is not public")


def _url_origin(parsed_url: ParseResult) -> Optional[Tuple[str, str, int]]:
    scheme = parsed_url.scheme.lower()
    if scheme not in {"http", "https"}:
        return None
    hostname = parsed_url.hostname
    if not hostname:
        return None
    default_port = 443 if scheme == "https" else 80
    return (scheme, hostname.lower(), parsed_url.port or default_port)


def _is_trusted_torrent_fetch_url(url: str) -> bool:
    parsed = urlparse(url)
    origin = _url_origin(parsed)
    if origin is None:
        return False

    for key in _TRUSTED_TORRENT_FETCH_URL_CONFIG_KEYS:
        configured_url = str(config.get(key, "") or "").strip()
        if not configured_url:
            continue
        configured_origin = _url_origin(urlparse(normalize_http_url(configured_url)))
        if configured_origin == origin:
            return True

    return False


def parse_transmission_url(url: str) -> Tuple[str, str, int, str]:
    """Parse Transmission URL into (protocol, host, port, path)."""
    parsed = urlparse(url)
    protocol = (parsed.scheme or "http").lower()
    if protocol not in ("http", "https"):
        protocol = "http"
    host = parsed.hostname or "localhost"
    port = parsed.port or 9091
    path = parsed.path or "/transmission/rpc"

    # Ensure path ends with /rpc
    if not path.endswith("/rpc"):
        path = path.rstrip("/") + "/transmission/rpc"

    return protocol, host, port, path


def bencode_decode(data: bytes) -> tuple:
    """Decode bencoded data. Returns (value, remaining_bytes)."""
    if data[0:1] == b'd':
        # Dictionary
        result = {}
        data = data[1:]
        while data[0:1] != b'e':
            key, data = bencode_decode(data)
            value, data = bencode_decode(data)
            result[key] = value
        return result, data[1:]
    elif data[0:1] == b'l':
        # List
        result = []
        data = data[1:]
        while data[0:1] != b'e':
            value, data = bencode_decode(data)
            result.append(value)
        return result, data[1:]
    elif data[0:1] == b'i':
        # Integer
        end = data.index(b'e')
        return int(data[1:end]), data[end + 1:]
    elif data[0:1].isdigit():
        # Byte string
        colon = data.index(b':')
        length = int(data[:colon])
        start = colon + 1
        return data[start:start + length], data[start + length:]
    else:
        first_byte = data[0:1]
        raise ValueError(
            f"Invalid bencode data: expected 'd', 'l', 'i', or digit, "
            f"got {first_byte!r}. First 20 bytes: {data[:20]!r}"
        )


def bencode_encode(data) -> bytes:
    """Encode data to bencode format."""
    if isinstance(data, dict):
        # Keys must be sorted (bencode spec requirement)
        result = b'd'
        for key in sorted(data.keys()):
            result += bencode_encode(key)
            result += bencode_encode(data[key])
        result += b'e'
        return result
    elif isinstance(data, list):
        result = b'l'
        for item in data:
            result += bencode_encode(item)
        result += b'e'
        return result
    elif isinstance(data, int):
        return f'i{data}e'.encode()
    elif isinstance(data, bytes):
        return f'{len(data)}:'.encode() + data
    elif isinstance(data, str):
        encoded = data.encode('utf-8')
        return f'{len(encoded)}:'.encode() + encoded
    else:
        raise ValueError(
            f"Cannot bencode type {type(data).__name__}: "
            f"expected dict, list, int, bytes, or str. Value: {data!r}"
        )


def extract_info_hash_from_torrent(torrent_data: bytes) -> Optional[str]:
    """Extract info_hash from .torrent file data."""
    try:
        decoded, _ = bencode_decode(torrent_data)
        if b'info' not in decoded:
            return None

        info_bencoded = bencode_encode(decoded[b'info'])
        info_dict = decoded[b'info']
        if isinstance(info_dict, dict) and b'pieces' in info_dict:
            return hashlib.sha1(info_bencoded).hexdigest().lower()
        return hashlib.sha256(info_bencoded).hexdigest().lower()
    except Exception as e:
        logger.debug(f"Failed to parse torrent file: {e}")
        return None


def extract_hash_from_magnet(magnet_url: str) -> Optional[str]:
    """Extract info_hash from a magnet URL."""
    if not magnet_url.startswith("magnet:"):
        return None

    parsed = urlparse(magnet_url)
    params = parse_qs(parsed.query)

    def extract_btmh(value: str) -> Optional[str]:
        raw_value = value.strip()
        if not raw_value:
            return None

        data: Optional[bytes] = None
        if re.fullmatch(r"[a-fA-F0-9]+", raw_value):
            if len(raw_value) % 2 != 0:
                return None
            try:
                data = bytes.fromhex(raw_value)
            except ValueError:
                return None
        else:
            padded = raw_value.upper() + "=" * (-len(raw_value) % 8)
            try:
                data = base64.b32decode(padded, casefold=True)
            except Exception:
                return None

        if not data:
            return None

        if len(data) >= 34 and data[0] == 0x12 and data[1] == 0x20:
            digest = data[2:34]
            if len(digest) == 32:
                return digest.hex().lower()

        if len(data) == 32:
            return data.hex().lower()

        return None

    xt_values = params.get("xt", [])

    for xt in xt_values:
        # Format: urn:btih:<hash> (32 or 40 chars)
        match = re.match(r"urn:btih:([a-fA-F0-9]{40}|[a-zA-Z0-9]{32})", xt)
        if match:
            hash_value = match.group(1)

            # 40-char hex or 32-char hex (ED2K) - return as-is
            if len(hash_value) == 40 or re.match(r'^[a-fA-F0-9]{32}$', hash_value):
                return hash_value.lower()

            # 32-char base32 - decode to hex
            if re.match(r'^[A-Z2-7]{32}$', hash_value.upper()):
                try:
                    return base64.b32decode(hash_value.upper()).hex().lower()
                except Exception:
                    pass

            # Fallback: return as-is
            return hash_value.lower()

    for xt in xt_values:
        if xt.startswith("urn:btmh:"):
            btmh_value = xt[len("urn:btmh:"):]
            btmh_hash = extract_btmh(btmh_value)
            if btmh_hash:
                return btmh_hash

    return None
