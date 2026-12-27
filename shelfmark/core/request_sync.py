"""Incremental snapshots for the requests sidebar, dashboard and command palette."""

import hashlib
import json
import secrets

from shelfmark.core.cache import CacheService

# Detail-only fields such as descriptions and ISBNs stay on the normal list/detail API.
_LIST_FIELDS = (
    "id", "user_id", "status", "content_type", "title", "author", "cover_url",
    "provider", "provider_id", "created_at", "updated_at", "completed_at",
    "requester_username", "requester_display_name", "handled_by_username",
    "handled_by_display_name", "admin_note", "series_pack_offer", "requester_count",
    "is_manual_request", "prefer_alternate_version", "is_released", "expected_release_date",
)


class RequestSnapshots:
    """Keep only ordered ID -> fingerprint maps, never cached request data."""

    def __init__(self):
        self._cache = CacheService(max_size=128)

    def sync(self, rows: list[dict], token: str, viewer: tuple[int | None, bool]) -> dict:
        # Always start with the current authorization-filtered page. Cache eviction,
        # role changes, restarts and requests landing on another worker are full syncs.
        cached = self._cache.get(token)
        previous = cached[1] if cached and cached[0] == viewer else None
        fingerprints = {}
        changed = []
        for row in rows:
            item = {key: row[key] for key in _LIST_FIELDS if row.get(key) is not None}
            # Timestamps are only precise to a second and miss changes in joined tables.
            digest = hashlib.blake2b(json.dumps(item).encode(), digest_size=16).digest()
            fingerprints[row["id"]] = digest
            if previous is None or previous.get(row["id"]) != digest:
                changed.append(item)

        result = {"requests": changed}
        if previous is not None:
            result["delta"] = True
            if list(previous) != list(fingerprints):
                # Exact membership/order covers deletions, promotions and page boundaries.
                result["order"] = list(fingerprints)
            elif not changed:
                return {**result, "snapshot": token}

        snapshot = secrets.token_urlsafe(16)
        self._cache.set(snapshot, (viewer, fingerprints), ttl=1800)
        return {**result, "snapshot": snapshot}
