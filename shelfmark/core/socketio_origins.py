"""Socket.IO origin check matching python-engineio's same-origin rule plus configured extras."""

from __future__ import annotations

from typing import Any, Callable


def _first(header_value: str) -> str:
    return header_value.split(",", 1)[0].strip()


def _own_origins(environ: dict[str, Any]) -> set[str]:
    origins: set[str] = set()
    scheme = environ.get("wsgi.url_scheme", "http")
    host = environ.get("HTTP_HOST")
    if host:
        origins.add(f"{scheme}://{host}")
        if "HTTP_X_FORWARDED_PROTO" in environ or "HTTP_X_FORWARDED_HOST" in environ:
            fwd_scheme = _first(environ.get("HTTP_X_FORWARDED_PROTO", scheme))
            fwd_host = _first(environ.get("HTTP_X_FORWARDED_HOST", host))
            origins.add(f"{fwd_scheme}://{fwd_host}")
    return origins


def build_cors_allowed_origins(
    extra_origins: list[str],
) -> None | str | Callable[[str | None, dict[str, Any]], bool]:
    """Return a value for Flask-SocketIO's ``cors_allowed_origins``.

    With no extras this is ``None`` (python-engineio's built-in same-origin check).
    """
    cleaned = [o.strip() for o in extra_origins if o and o.strip()]
    if not cleaned:
        return None
    if "*" in cleaned:
        return "*"
    extras = {origin.lower() for origin in cleaned}

    def is_allowed(origin: str | None, environ: dict[str, Any]) -> bool:
        if not origin:
            return True
        return origin in _own_origins(environ) or origin.lower() in extras

    return is_allowed
