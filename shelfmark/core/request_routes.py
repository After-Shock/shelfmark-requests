"""Request management API routes.

Registers /api/requests endpoints for the book request workflow.
Authenticated users can create requests; admins can approve/deny them.
"""

from datetime import date, datetime, time as dt_time
import os
import re
import threading
from functools import wraps
from typing import Callable
from zoneinfo import ZoneInfo

from flask import Flask, Response, jsonify, request, session

from shelfmark.core import calibre_library, mam
from shelfmark.core.audiobookshelf import abs_client
from shelfmark.core.logger import setup_logger
from shelfmark.core import request_quota
from shelfmark.core.request_db import _ACTIVE_GROUP_STATUSES, RequestDB, RequestLimitReached
from shelfmark.core.request_notifications import send_request_notification
from shelfmark.core.user_db import UserDB

logger = setup_logger(__name__)
RELEASE_TIMEZONE = ZoneInfo("America/New_York")
RELEASE_ACTIVATION_HOUR = 9
_PROVIDER_FUTURE_RELEASE_DATE_KEY = "_provider_future_release_date"


def _normalize_release_date(raw_value: object) -> str | None:
    """Normalize user/provider release dates to YYYY-MM-DD when possible."""
    if not isinstance(raw_value, str):
        return None
    value = raw_value.strip()
    if not value:
        return None

    for parser in (date.fromisoformat, datetime.fromisoformat):
        try:
            parsed = parser(value)
        except ValueError:
            continue
        if isinstance(parsed, datetime):
            return parsed.date().isoformat()
        return parsed.isoformat()
    return None


def _should_start_as_prerelease(is_released: bool | None, expected_release_date: str | None) -> bool:
    """Return True when a request should be held until its future release date."""
    if is_released is not False or not expected_release_date:
        return False
    release_ready_at = _release_ready_datetime(expected_release_date)
    if release_ready_at is None:
        return False
    return datetime.now(RELEASE_TIMEZONE) < release_ready_at


def _is_future_release_date(expected_release_date: str | None) -> bool:
    """Return True when the supplied release date/time is still in the future."""
    release_ready_at = _release_ready_datetime(expected_release_date)
    if release_ready_at is None:
        return False
    return datetime.now(RELEASE_TIMEZONE) < release_ready_at


def _release_ready_datetime(expected_release_date: str | None) -> datetime | None:
    """Return the 9:00 AM America/New_York activation time for an ISO release date."""
    if not expected_release_date:
        return None
    try:
        release_date = date.fromisoformat(expected_release_date)
    except ValueError:
        return None
    return datetime.combine(
        release_date,
        dt_time(hour=RELEASE_ACTIVATION_HOUR),
        tzinfo=RELEASE_TIMEZONE,
    )


def _provider_expected_release_date(req: dict, raw_publish_date: object) -> tuple[str | None, str | None]:
    """Return the persisted date and provider-derived future date, if any."""
    publish_date = _normalize_release_date(raw_publish_date)
    if publish_date and _is_future_release_date(publish_date):
        return publish_date, publish_date
    if req.get("is_released"):
        return None, None
    return publish_date, None


def _backfill_missing_metadata(request_db: RequestDB, request_id: int, req: dict) -> dict:
    """Populate provider metadata for requests created without a search result."""
    if req.get("provider") and req.get("provider_id"):
        return req

    logger.info(f"Request #{request_id} missing metadata, searching...")
    try:
        from shelfmark.metadata_providers import (
            MetadataSearchOptions,
            get_configured_provider,
            get_enabled_providers,
            get_provider,
            get_provider_kwargs,
        )

        configured = get_configured_provider(content_type=req.get("content_type", "ebook"))

        def providers():
            # A provider outage (Google Books 503s) shouldn't fail the request when
            # another enabled provider can identify the book.
            if configured:
                yield configured
            for name in get_enabled_providers():
                if configured and name == configured.name:
                    continue
                try:
                    candidate = get_provider(name, **get_provider_kwargs(name))
                    if candidate.is_available():
                        yield candidate
                except Exception as e:
                    logger.warning(f"Metadata provider {name} unavailable: {e}")

        title = req.get("title", "")
        author = req.get("author", "")
        search_attempts = [f"{title} {author}".strip(), title] if author else [title]
        from shelfmark.core.text_matching import normalize_text, titles_match

        norm_author = normalize_text(author or "")

        def matches(candidate):
            if not titles_match(title, candidate.title):
                return False
            if not norm_author:
                return True
            return any(
                name and (norm_author in name or name in norm_author)
                for name in map(normalize_text, candidate.authors or [])
            )

        best_match = None
        for provider in providers():
            for attempt in search_attempts:
                try:
                    results = provider.search(MetadataSearchOptions(query=attempt))
                    best_match = next((book for book in results if matches(book)), None)
                except Exception as e:
                    logger.warning(f"Request #{request_id} metadata search on {provider.name} failed: {e}")
                if best_match:
                    break
            if best_match:
                break

        if best_match is None:
            logger.warning(
                f"Request #{request_id} metadata search returned no matching title/author for '{title}' ({author})"
            )
            return req
        expected_release_date, provider_future_release_date = _provider_expected_release_date(
            req, getattr(best_match, "publish_date", None)
        )
        updated = request_db.update_request_metadata(
            request_id,
            provider=provider.name,
            provider_id=best_match.provider_id,
            expected_release_date=expected_release_date,
        )
        refreshed = updated or request_db.get_request(request_id) or req
        if provider_future_release_date:
            refreshed = dict(refreshed)
            refreshed[_PROVIDER_FUTURE_RELEASE_DATE_KEY] = provider_future_release_date
        logger.info(f"Request #{request_id} metadata updated: {provider.name}:{best_match.provider_id}")
        return refreshed
    except Exception as e:
        logger.error(f"Failed to fetch metadata for request #{request_id}: {e}")
        return req


def _move_to_prerelease_if_future_release(
    request_db: RequestDB,
    request_id: int,
    req: dict,
    admin_user_id: int | None,
) -> dict | None:
    """Move ebook requests with future release metadata into prerelease hold."""
    provider_future_release_date = req.pop(_PROVIDER_FUTURE_RELEASE_DATE_KEY, None)
    if req.get("content_type", "ebook") != "ebook":
        return None

    expected_release_date = _normalize_release_date(provider_future_release_date)
    if not _is_future_release_date(expected_release_date):
        return None

    request_db.update_request_metadata(
        request_id,
        expected_release_date=expected_release_date,
        is_released=False,
        hidden_from_admin=False,
    )
    updated = request_db.update_request_status(
        request_id,
        "prerelease_requested",
        approved_by=admin_user_id,
    )
    refreshed = updated or request_db.get_request(request_id) or req
    logger.info(
        "Request #%s moved to prerelease automatically for release date %s",
        request_id,
        expected_release_date,
    )
    return refreshed


def _get_auth_mode():
    """Get current auth mode from config (fails closed on read error)."""
    from shelfmark.core.auth_modes import load_active_auth_mode

    return load_active_auth_mode()


def _require_auth(f):
    """Decorator requiring an authenticated session."""
    @wraps(f)
    def decorated(*args, **kwargs):
        auth_mode = _get_auth_mode()
        if auth_mode != "none":
            if "user_id" not in session:
                return jsonify({"error": "Authentication required"}), 401
        return f(*args, **kwargs)
    return decorated


def _require_admin(f):
    """Decorator requiring admin session."""
    @wraps(f)
    def decorated(*args, **kwargs):
        auth_mode = _get_auth_mode()
        if auth_mode != "none":
            if "user_id" not in session:
                return jsonify({"error": "Authentication required"}), 401
            if not session.get("is_admin", False):
                return jsonify({"error": "Admin access required"}), 403
        return f(*args, **kwargs)
    return decorated


def _get_db_user_id() -> int | None:
    """Get the database user ID from session."""
    return session.get("db_user_id")


def _is_admin() -> bool:
    """Check if current user is admin."""
    auth_mode = _get_auth_mode()
    if auth_mode == "none":
        return True
    return session.get("is_admin", False)


def _broadcast_request_update(request_data: dict | None = None) -> None:
    """Broadcast a request_update event via WebSocket."""
    try:
        from shelfmark.api.websocket import ws_manager
        if ws_manager and ws_manager.is_enabled():
            ws_manager.socketio.emit("request_update", request_data or {})
    except Exception as e:
        logger.warning(f"Failed to broadcast request update: {e}")


def _send_pushover(req: dict, user_db: UserDB, heading: str, note: str | None = None) -> None:
    """Pushover alert to the admin about a request (best-effort).

    Alerts cover failed searches, reviewable releases and weekly limits.
    """
    try:
        from shelfmark.core.pushover_notifications import send_new_request_pushover
        user_id = req.get("user_id")
        requester = None
        if user_id:
            user = user_db.get_user(user_id=user_id)
            if user:
                requester = user.get("username")
        send_new_request_pushover(
            title=req.get("title", "Unknown"),
            author=req.get("author"),
            requester=requester,
            content_type=req.get("content_type", "ebook"),
            heading=heading,
            request_id=req.get("id"),
            note=note,
        )
    except Exception as e:
        logger.warning(f"Failed to send Pushover notification for request #{req.get('id')}: {e}")


def _notify_admin(
    req: dict, user_db: UserDB, event: str, heading: str, note: str, pushover: bool = True,
) -> None:
    """Discord (and, when the admin must act, Pushover) alert for an existing request (best-effort)."""
    try:
        from shelfmark.core.pushover_notifications import send_new_request_pushover
        from shelfmark.core.discord_notifications import send_discord_new_request

        user = user_db.get_user(user_id=req["user_id"]) if req.get("user_id") else None
        requester = (user or {}).get("username")
        common = dict(title=req.get("title", "Unknown"), author=req.get("author"), requester=requester,
                      content_type=req.get("content_type", "ebook"), note=note)
        if pushover:
            send_new_request_pushover(heading=heading, request_id=req.get("id"), **common)
        send_discord_new_request(cover_url=req.get("cover_url"), event=event, **common)
    except Exception as e:
        logger.warning(f"Admin '{event}' notification failed for request #{req.get('id')}: {e}")


def _send_discord_new_request(req: dict, user_db: UserDB) -> None:
    """Send Discord embed notification on new request (best-effort)."""
    try:
        from shelfmark.core.discord_notifications import send_discord_new_request
        requester = req.get("requester_username")
        if not requester:
            user_id = req.get("user_id")
            if user_id:
                user = user_db.get_user(user_id=user_id)
                if user:
                    requester = user.get("username")
        send_discord_new_request(
            title=req.get("title", "Unknown"),
            author=req.get("author"),
            requester=requester,
            content_type=req.get("content_type", "ebook"),
            cover_url=req.get("cover_url"),
            prefer_alternate_version=bool(req.get("prefer_alternate_version", False)),
        )
    except Exception as e:
        logger.warning(f"Discord new-request notification failed for #{req.get('id')}: {e}")


def _send_discord_book_available(req: dict) -> None:
    """Send Discord embed notification when a book is fulfilled (best-effort)."""
    try:
        from shelfmark.core.discord_notifications import send_discord_book_available
        send_discord_book_available(
            title=req.get("title", "Unknown"),
            author=req.get("author"),
            requester=req.get("requester_username"),
            cover_url=req.get("cover_url"),
        )
    except Exception as e:
        logger.warning(f"Discord book-available notification failed for #{req.get('id')}: {e}")


def _send_group_status_notifications(
    request_db: RequestDB,
    user_db: UserDB,
    request_id: int,
    status_override: str | None = None,
) -> None:
    """Send a status notification to every active member of a request group."""
    for member in request_db.get_request_group(request_id, active_only=True):
        try:
            user = user_db.get_user(user_id=member["user_id"])
            email = (user or {}).get("email")
            if not email:
                continue
            send_request_notification(
                email,
                member.get("title", "Unknown"),
                status_override or member["status"],
                member.get("admin_note"),
            )
        except Exception as exc:
            logger.warning(
                "Request notification failed for user %s: %s", member["user_id"], exc
            )


def _requests_enabled() -> bool:
    """Check if the request system should be active (requires auth)."""
    return _get_auth_mode() != "none"


# Module-level guard against concurrent auto-downloads for the same request
_in_flight_downloads: set = set()
_in_flight_lock = threading.Lock()


def _acquire_download_slot(request_id: int) -> bool:
    with _in_flight_lock:
        if request_id in _in_flight_downloads:
            return False
        _in_flight_downloads.add(request_id)
        return True


def _release_download_slot(request_id: int) -> None:
    with _in_flight_lock:
        _in_flight_downloads.discard(request_id)


def _resolve_canonical_request(request_db: RequestDB, req: dict) -> dict:
    """Return the current canonical request for download work and slot identity."""
    canonical_id = req.get("canonical_request_id") or req["id"]
    if canonical_id == req["id"]:
        return req
    return request_db.get_request(canonical_id) or req


def _quota_user(user_db: UserDB, user_id: int) -> dict:
    """The user's row for weekly-limit checks; an unknown user counts as a regular user."""
    user = user_db.get_user(user_id=user_id)
    return {**user, "id": user_id} if isinstance(user, dict) else {"id": user_id, "role": "user"}


def _start_approved_request(
    request_db: RequestDB,
    user_db: UserDB,
    request_id: int,
    updated: dict,
    admin_user_id: int | None,
    admin_username: str | None,
    *,
    notify_approved: bool = True,
) -> dict:
    """Fill in metadata for a just-approved request and start its download.

    A book that turns out not to be released yet goes to the pre-release hold
    instead. Returns the request as it now stands.
    """
    updated = _backfill_missing_metadata(request_db, request_id, updated)

    prerelease = _move_to_prerelease_if_future_release(
        request_db, request_id, updated, admin_user_id
    )
    if prerelease:
        _broadcast_request_update(prerelease)
        return prerelease

    _broadcast_request_update(updated)
    if notify_approved:
        _send_group_status_notifications(request_db, user_db, request_id, "approved")

    # Resolve linked route IDs to the live canonical before reserving work.
    download_request = _resolve_canonical_request(request_db, updated)
    canonical_request_id = download_request["id"]
    if _acquire_download_slot(canonical_request_id):
        threading.Thread(
            target=_auto_download_request,
            args=(request_db, user_db, canonical_request_id, download_request, admin_user_id, admin_username),
            daemon=True,
        ).start()
    else:
        logger.info(f"Request #{canonical_request_id} already being auto-downloaded, skipping")
    return updated


def _auto_approve_request(request_db: RequestDB, user_db: UserDB, req: dict) -> dict:
    """Approve a new request on the user's behalf and start it in the background."""
    request_id = req["id"]
    if req.get("status") != "approved":
        updated = request_db.update_request_status(request_id, "approved") or req
    else:
        updated = req
    logger.info(f"Request #{request_id} approved automatically")

    def start() -> None:
        try:
            _start_approved_request(request_db, user_db, request_id, dict(updated), None, None)
        except Exception as exc:
            logger.exception("Could not start auto-approved request #%s", request_id)
            _set_request_status(request_db, user_db, request_id, "failed", admin_note=f"Error: {exc}")

    threading.Thread(target=start, daemon=True, name=f"auto-approve-{request_id}").start()
    return updated


def register_request_routes(app: Flask, request_db: RequestDB, user_db: UserDB) -> None:
    """Register request management routes on the Flask app."""

    if not _requests_enabled():
        logger.info("Request routes disabled (auth_mode=none)")
        return

    @app.route("/api/requests", methods=["POST"])
    @_require_auth
    def create_request_route():
        """Create a new book request."""
        db_user_id = _get_db_user_id()
        if not db_user_id:
            return jsonify({"error": "User session not found"}), 401

        data = request.get_json() or {}
        title = (data.get("title") or "").strip()
        if not title:
            return jsonify({"error": "Title is required"}), 400

        content_type = data.get("content_type", "ebook")
        if content_type not in ("ebook", "audiobook"):
            return jsonify({"error": "content_type must be 'ebook' or 'audiobook'"}), 400

        author = (data.get("author") or "").strip()

        # ABS duplicate check for audiobooks (fail open if ABS unreachable)
        prefer_alternate_version = bool(data.get("prefer_alternate_version", False)) and content_type == "audiobook"
        is_manual_request = bool(data.get("is_manual_request", False))
        raw_is_released = data.get("is_released")
        if raw_is_released is not None and type(raw_is_released) is not bool:
            return jsonify({"error": "is_released must be a boolean or null"}), 400
        is_released = raw_is_released
        expected_release_date = _normalize_release_date(data.get("expected_release_date"))
        start_as_prerelease = _should_start_as_prerelease(is_released, expected_release_date)
        abs_warning = False
        if content_type == "audiobook":
            try:
                abs_match = abs_client.find_match(title, author or "")
                if abs_match:
                    if prefer_alternate_version:
                        # User wants graphic/dramatized — warn but allow
                        abs_warning = True
                    else:
                        return jsonify({
                            "error": "Already in your Audiobookshelf library",
                            "abs_match": {
                                "title": abs_match["title"],
                                "author": abs_match["author"],
                            },
                        }), 409
            except Exception as e:
                logger.warning("ABS duplicate check failed (skipping): %s", e)
        else:
            # Calibre library duplicate check for ebooks (fail open if unreadable)
            try:
                library_match = calibre_library.find_match(_strip_edition_tags(title), author or "")
            except Exception as e:
                logger.warning("Calibre library duplicate check failed (skipping): %s", e)
                library_match = None
            if library_match:
                return jsonify({
                    "error": "Already in your Ebooks library",
                    "library_match": library_match,
                }), 409

        requester = _quota_user(user_db, db_user_id)
        quota_limit = request_quota.limit_for(requester)
        try:
            req, outcome = request_db.create_or_join_request(
                user_id=db_user_id,
                quota_limit=quota_limit,
                quota_since=request_quota.counting_since(requester) if quota_limit is not None else None,
                title=title,
                content_type=content_type,
                author=author or None,
                year=(data.get("year") or "").strip() or None,
                cover_url=data.get("cover_url"),
                description=data.get("description"),
                isbn_10=data.get("isbn_10"),
                isbn_13=data.get("isbn_13"),
                provider=data.get("provider"),
                provider_id=data.get("provider_id"),
                series_name=data.get("series_name"),
                series_position=data.get("series_position"),
                prefer_alternate_version=prefer_alternate_version,
                is_manual_request=is_manual_request,
                is_released=is_released,
                expected_release_date=expected_release_date,
                status="prerelease_requested" if start_as_prerelease else "approved",
            )
        except RequestLimitReached as e:
            quota = request_quota.quota_for(request_db, requester)
            return jsonify({"error": f"{e}. Your requests reset on Monday.", "quota": quota}), 429
        except ValueError as e:
            return jsonify({"error": str(e)}), 400

        quota = request_quota.quota_for(request_db, requester)
        if outcome == "created":
            logger.info(f"Request created: #{req['id']} '{title}' by user {db_user_id}")
            _send_discord_new_request(req, user_db)
            if req["status"] in ("pending", "approved"):
                req = _auto_approve_request(request_db, user_db, req)
            else:
                _broadcast_request_update(req)
            if quota and quota["remaining"] == 0:
                _send_pushover(
                    req, user_db, "Weekly Request Limit Reached",
                    f"{requester.get('username')} has used all {quota['limit']} requests this week.",
                )

        response_data = dict(req)
        response_data["quota"] = quota
        response_data["joined_existing"] = outcome == "joined"
        response_data["already_joined"] = outcome == "already_joined"
        if abs_warning:
            response_data["warning"] = "Standard version already in library — request submitted for graphic/dramatized version"
        return jsonify(response_data), 201 if outcome == "created" else 200

    def tracker_owner():
        if _get_auth_mode() == "builtin" and session.get("is_admin") and session.get("user_id"):
            owner = mam.account()
            if owner and owner.admin_id == _get_db_user_id():
                return owner
        return None

    @app.route("/api/requests/<int:request_id>/mam/download", methods=["POST"])
    @_require_admin
    def approve_mam_download(request_id):
        owner = tracker_owner()
        if not owner or request.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin":
            return jsonify(error="Access denied"), 403
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or "tid" not in data:
            return jsonify(error="Select a torrent to approve"), 400
        if data.get("confirm_seeding") is not True:
            return jsonify(error="Confirm the full download and seeding requirements first."), 400
        try:
            torrent = mam.tracker.download(owner, request_db.get_request(request_id), data["tid"])
        except mam.TrackerError as exc:
            return jsonify(error=str(exc)), 502
        if torrent is None:
            return jsonify(error="This offer is no longer available. Refresh requests."), 409
        return Response(torrent, mimetype="application/x-bittorrent", headers={
            "Content-Disposition": f'attachment; filename="book-{request_id}.torrent"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        })

    @app.route("/api/requests", methods=["GET"])
    @_require_auth
    def list_requests_route():
        """List own requests and shared pre-releases; admins see all canonical rows."""
        status_filter = request.args.get("status")
        try:
            limit = min(int(request.args.get("limit", 100)), 1000)
        except ValueError:
            limit = 100
        try:
            offset = max(0, int(request.args.get("offset", 0)))
        except ValueError:
            offset = 0

        user_id = None if _is_admin() else _get_db_user_id()
        list_kwargs = {
            "user_id": user_id,
            "status": status_filter,
            "limit": limit,
            "offset": offset,
        }
        if _is_admin():
            list_kwargs["include_hidden_active_for_admin"] = True
        else:
            list_kwargs["include_shared_prereleases"] = True

        requests_list = request_db.list_requests(**list_kwargs)
        count_kwargs = {"user_id": user_id, "status": status_filter}
        if _is_admin():
            count_kwargs["include_hidden_active_for_admin"] = True
        else:
            count_kwargs["include_shared_prereleases"] = True
        total = request_db.count_requests(**count_kwargs)

        owner = tracker_owner()
        if owner:
            requests_list = list(requests_list)
            for i, row in enumerate(requests_list):
                review = mam.tracker.review_for(owner, row)
                if review:
                    requests_list[i] = dict(row, mam_review=review)
        response = jsonify({
            "requests": requests_list,
            "total": total,
            "limit": limit,
            "offset": offset,
        })
        if owner:
            response.cache_control.no_store = True
        return response

    @app.route("/api/requests/counts", methods=["GET"])
    @_require_auth
    def request_counts_route():
        """Get request counts by status for badge display."""
        user_id = None if _is_admin() else _get_db_user_id()
        count_kwargs = {"user_id": user_id}
        if _is_admin():
            count_kwargs["include_hidden_active_for_admin"] = True
        else:
            count_kwargs["include_shared_prereleases"] = True
        counts = request_db.get_request_counts(**count_kwargs)

        # Get unviewed count and weekly limit for non-admins
        if not _is_admin():
            unviewed = request_db.get_unviewed_count(user_id)
            counts["unviewed"] = unviewed
            counts["quota"] = request_quota.quota_for(request_db, _quota_user(user_db, user_id))
            counts["report_quota"] = request_quota.report_quota_for(request_db, _quota_user(user_db, user_id))
        else:
            from shelfmark.core import report_db
            counts["reports_needing_action"] = report_db.count_reports(
                request_db, ["needs_action", "awaiting_approval"])

        return jsonify(counts)

    @app.route("/api/requests/mark-viewed", methods=["POST"])
    @_require_auth
    def mark_requests_viewed_route():
        """Mark all requests as viewed for the current user."""
        user_id = _get_db_user_id()
        user_db.update_requests_last_viewed(user_id)
        logger.debug(f"User {user_id} marked requests as viewed")
        return jsonify({"success": True})

    @app.route("/api/requests/<int:request_id>", methods=["GET"])
    @_require_auth
    def get_request_route(request_id):
        """Read an owned request or shared pre-release; admins can read all."""
        req = request_db.get_request(request_id)
        if not req:
            return jsonify({"error": "Request not found"}), 404

        if not _is_admin() and req["user_id"] != _get_db_user_id() and req["status"] != "prerelease_requested":
            return jsonify({"error": "Access denied"}), 403

        return jsonify(req)

    @app.route("/api/requests/<int:request_id>", methods=["DELETE"])
    @_require_auth
    def delete_request_route(request_id):
        """Delete/hide a request. Owners delete permanently; admins hide from their view."""
        req = request_db.get_request(request_id)
        if not req:
            return jsonify({"error": "Request not found"}), 404

        is_admin = _is_admin()
        is_owner = req["user_id"] == _get_db_user_id()

        if not is_admin and not is_owner:
            return jsonify({"error": "Access denied"}), 403

        if req["status"] not in {"fulfilled", "denied", "failed", "cancelled"}:
            return jsonify({"error": "Only requests in History can be removed"}), 400

        if is_admin and not is_owner:
            # Admin hiding a request removes the entire group from the admin queue.
            canonical = request_db.hide_request_group_from_admin(request_id)
            logger.info(f"Request group for #{request_id} hidden from admin view")
            if canonical:
                _broadcast_request_update(canonical)
            return jsonify({"success": True, "action": "hidden"})
        else:
            # Owner permanently deleting their own request.
            promoted = request_db.delete_user_request(request_id, req["user_id"])
            logger.info(f"Request #{request_id} permanently deleted by owner")
            _broadcast_request_update({"id": request_id, "deleted": True})
            if promoted:
                _broadcast_request_update(promoted)
            return jsonify({"success": True, "action": "deleted"})

    @app.route("/api/requests/<int:request_id>/approve", methods=["POST"])
    @_require_admin
    def approve_request_route(request_id):
        """Approve a request and trigger auto-download."""
        req = request_db.get_request(request_id)
        if not req:
            return jsonify({"error": "Request not found"}), 404

        if req["status"] != "pending":
            return jsonify({"error": f"Cannot approve a request with status '{req['status']}'"}), 400

        admin_user_id = _get_db_user_id()

        # Update to approved first
        updated = request_db.update_request_status(
            request_id, "approved", approved_by=admin_user_id
        )
        logger.info(f"Request #{request_id} approved by admin {admin_user_id}")
        return jsonify(_start_approved_request(
            request_db, user_db, request_id, updated, admin_user_id, session.get("user_id")
        ))

    @app.route("/api/requests/<int:request_id>/deny", methods=["POST"])
    @_require_admin
    def deny_request_route(request_id):
        """Deny a request with optional admin note. Can be used on any status."""
        req = request_db.get_request(request_id)
        if not req:
            return jsonify({"error": "Request not found"}), 404

        # Allow deny on any status - admin can reject at any time
        data = request.get_json() or {}
        admin_note = (data.get("admin_note") or "").strip() or None
        admin_user_id = _get_db_user_id()

        updated = request_db.update_request_status(
            request_id, "denied",
            admin_note=admin_note, approved_by=admin_user_id
        )
        logger.info(f"Request #{request_id} denied by admin {admin_user_id} (was {req['status']})")
        if req["status"] in ("approved", "downloading"):
            _cancel_request_download(updated)
        _broadcast_request_update(updated)

        _send_group_status_notifications(request_db, user_db, request_id, "denied")

        return jsonify(updated)

    @app.route("/api/requests/<int:request_id>/status", methods=["PUT"])
    @_require_admin
    def update_request_status_route(request_id):
        """Admin: manually update request status to any value."""
        req = request_db.get_request(request_id)
        if not req:
            return jsonify({"error": "Request not found"}), 404

        data = request.get_json() or {}
        new_status = data.get("status")
        if not new_status:
            return jsonify({"error": "status is required"}), 400

        valid_statuses = [
            "pending",
            "prerelease_requested",
            "approved",
            "denied",
            "downloading",
            "fulfilled",
            "failed",
            "cancelled",
            "no_sources_requested",
        ]
        if new_status not in valid_statuses:
            return jsonify({"error": f"Invalid status. Must be one of: {', '.join(valid_statuses)}"}), 400
        if new_status == "prerelease_requested":
            return jsonify({"error": "Use /move-to-prerelease with a future expected_release_date"}), 400

        admin_note = (data.get("admin_note") or "").strip() or None
        admin_user_id = _get_db_user_id()

        updated = request_db.update_request_status(
            request_id, new_status,
            admin_note=admin_note, approved_by=admin_user_id
        )
        logger.info(f"Request #{request_id} status changed to '{new_status}' by admin {admin_user_id} (was {req['status']})")
        if new_status == "denied" and req["status"] in ("approved", "downloading"):
            _cancel_request_download(updated)
        _broadcast_request_update(updated)

        if new_status in ["approved", "denied", "fulfilled", "failed"]:
            _send_group_status_notifications(request_db, user_db, request_id, new_status)
        if new_status == "fulfilled":
            _send_discord_book_available(updated)

        return jsonify(updated)

    @app.route("/api/requests/<int:request_id>/activate", methods=["POST"])
    @_require_admin
    def activate_prerelease_request_route(request_id):
        """Activate a prerelease request immediately, approving and starting its download."""
        req = request_db.get_request(request_id)
        if not req:
            return jsonify({"error": "Request not found"}), 404
        if req["status"] != "prerelease_requested":
            return jsonify({"error": f"Cannot activate a request with status '{req['status']}'"}), 400

        admin_user_id = _get_db_user_id()
        admin_username = session.get("user_id")
        request_db.update_request_metadata(
            request_id,
            is_released=True,
            clear_expected_release_date=True,
        )
        updated = request_db.update_request_status(
            request_id, "approved", approved_by=admin_user_id
        )
        logger.info(f"Request #{request_id} activated from prerelease by admin {admin_user_id}")
        _send_group_status_notifications(request_db, user_db, request_id, "activated")
        updated = _start_approved_request(
            request_db,
            user_db,
            request_id,
            updated,
            admin_user_id,
            admin_username,
            notify_approved=False,
        )
        return jsonify(updated)

    @app.route("/api/requests/<int:request_id>/move-to-prerelease", methods=["POST"])
    @_require_admin
    def move_request_to_prerelease_route(request_id):
        """Move a request into prerelease hold until its release date arrives."""
        req = request_db.get_request(request_id)
        if not req:
            return jsonify({"error": "Request not found"}), 404
        if req["status"] not in {"pending", "approved", "failed"}:
            return jsonify({"error": f"Cannot move a request with status '{req['status']}' to prerelease"}), 400

        data = request.get_json() or {}
        expected_release_date = _normalize_release_date(data.get("expected_release_date"))
        if not expected_release_date:
            return jsonify({"error": "expected_release_date must be an ISO date"}), 400
        if not _is_future_release_date(expected_release_date):
            return jsonify({"error": "expected_release_date must be a future date"}), 400

        admin_user_id = _get_db_user_id()
        request_db.update_request_metadata(
            request_id,
            expected_release_date=expected_release_date,
            is_released=False,
            hidden_from_admin=False,
        )
        updated = request_db.update_request_status(
            request_id, "prerelease_requested", approved_by=admin_user_id
        )
        logger.info(f"Request #{request_id} moved to prerelease by admin {admin_user_id}")
        _broadcast_request_update(updated)
        return jsonify(updated)

    @app.route("/api/requests/<int:request_id>/retry", methods=["POST"])
    @_require_admin
    def retry_request_route(request_id):
        """Retry a non-cancelled failed, denied, downloading, or approved request."""
        req = request_db.get_request(request_id)
        if not req:
            return jsonify({"error": "Request not found"}), 404
        if req["status"] == "cancelled":
            return jsonify({"error": "Cancelled requests cannot be retried"}), 409

        if req["status"] not in ("failed", "denied", "downloading", "approved"):
            return jsonify({"error": f"Cannot retry a request with status '{req['status']}'"}), 400

        admin_user_id = _get_db_user_id()

        request_db.update_request_metadata(
            request_id,
            hidden_from_admin=False,
        )
        # Update to approved status (ready for retry)
        updated = request_db.update_request_status(
            request_id, "approved", approved_by=admin_user_id
        )
        logger.info(f"Request #{request_id} retrying by admin {admin_user_id}")

        updated = _start_approved_request(
            request_db,
            user_db,
            request_id,
            updated,
            admin_user_id,
            session.get("user_id"),
            notify_approved=False,
        )
        return jsonify(updated)


    @app.route("/api/requests/<int:request_id>/series-pack", methods=["POST"])
    @_require_admin
    def series_pack_route(request_id):
        """Grab ({"accept": true}) or decline the series pack offered for a request."""
        req = request_db.get_request(request_id)
        if not req:
            return jsonify({"error": "Request not found"}), 404
        if req.get("status") != "failed" or not req.get("series_pack_offer"):
            return jsonify({"error": "No series pack is on offer for this request"}), 409
        admin_user_id = _get_db_user_id()

        if not (request.get_json(silent=True) or {}).get("accept"):
            updated = request_db.update_request_status(
                request_id, "failed", series_pack_offer="",
                admin_note=f"Series pack '{req['series_pack_offer']}' declined",
            )
            logger.info(f"Request #{request_id}: series pack declined by admin {admin_user_id}")
            _broadcast_request_update(updated)
            return jsonify(updated)

        updated = request_db.update_request_status(request_id, "approved", approved_by=admin_user_id)
        logger.info(f"Request #{request_id}: series pack accepted by admin {admin_user_id}")
        _broadcast_request_update(updated)
        download_request = _resolve_canonical_request(request_db, updated)
        if _acquire_download_slot(download_request["id"]):
            threading.Thread(
                target=_auto_download_request,
                args=(request_db, user_db, download_request["id"], download_request, admin_user_id,
                      session.get("user_id")),
                kwargs={"allow_series_pack": True},
                daemon=True,
            ).start()
        return jsonify(updated)


# Top search hit is often a dead md5 even when other copies download fine, so
# keep a few spares per request and fall through on download failure.
_MAX_RELEASE_ATTEMPTS = 5
_release_retries: dict[int, dict] = {}
# ponytail: in-memory, so a restart forgets dead copies; persist if retries keep repeating them
_failed_release_ids: dict[int, set[str]] = {}
_retry_lock = threading.Lock()


def _set_request_status(
    request_db: RequestDB,
    user_db: UserDB,
    request_id: int,
    status: str,
    *,
    notify_discord: bool = True,
    search_failed: bool = False,
    search_incomplete: bool = False,
    **kwargs,
) -> None:
    """Status change from background work: only if the request still exists and
    the admin hasn't denied it meanwhile (requests start downloading straight away,
    so a denial usually lands while work is still running)."""
    current = request_db.get_request(request_id)
    if current is not None and current.get("status") == "denied":
        logger.info("Request #%s was denied; not changing it to '%s'", request_id, status)
        return
    if current is not None:
        updated = request_db.update_request_status(request_id, status, **kwargs)
        _broadcast_request_update(updated)
        if status in {"fulfilled", "failed"}:
            _send_group_status_notifications(request_db, user_db, request_id, status)
        if status == "fulfilled" and updated and notify_discord:
            _send_discord_book_available(updated)
        # Series packs send their own alert. Keep private matches out of the payload.
        if status == "failed" and updated and not updated.get("series_pack_offer"):
            owner = mam.account()
            review = mam.tracker.review_for(owner, updated) if owner else None
            if review and review["hits"]:
                _send_pushover(updated, user_db, "Approval Required")
            elif search_failed and review and review.get("error"):
                _send_pushover(updated, user_db, "Secondary Search Failed",
                               "Open the request to review the search error before retrying.")
            elif search_failed:
                heading = "Search Incomplete" if search_incomplete else "No Sources Found"
                _send_pushover(updated, user_db, heading, kwargs.get("admin_note"))


def _queue_next_release(request_db: RequestDB, request_id: int) -> bool:
    """Queue the next untried release candidate for a request.

    Returns True if a download was queued, False if nothing is left to try.
    """
    from shelfmark.download import orchestrator as backend

    if (request_db.get_request(request_id) or {}).get("status") == "denied":
        # Denied while its search was running: don't start a download for it.
        forget_release_retries(request_id)
        return False

    with _retry_lock:
        state = _release_retries.get(request_id)
        if not state or not state["candidates"]:
            _release_retries.pop(request_id, None)
            return False
        release_data = state["candidates"].pop(0)
        state["attempted"] += 1
        attempt = state["attempted"]
        remaining = len(state["candidates"])
        user_db = state["user_db"]
        success, error_msg = backend.queue_release(
            release_data, priority=0,
            user_id=state["admin_user_id"],
            username=state["admin_username"],
        )
        if not remaining:
            _release_retries.pop(request_id, None)

    if not success:
        logger.warning(
            "Request #%s: failed to queue release %s/%s: %s",
            request_id, attempt, _MAX_RELEASE_ATTEMPTS, error_msg,
        )
        return _queue_next_release(request_db, request_id)

    task_id = release_data.get("source_id", "")
    # Clear any note from an earlier failed attempt ("Not found on ...").
    _set_request_status(
        request_db, user_db, request_id, "downloading", download_task_id=task_id, admin_note="", series_pack_offer=""
    )
    logger.info(
        "Request #%s: download queued (task=%s, release %s/%s)",
        request_id, task_id, attempt, _MAX_RELEASE_ATTEMPTS,
    )
    return True


def retry_next_release(request_db: RequestDB, request_id: int) -> bool:
    """Try the next release candidate after a download failed. False = give up."""
    failed = (request_db.get_request(request_id) or {}).get("download_task_id")
    if failed:
        with _retry_lock:
            _failed_release_ids.setdefault(request_id, set()).add(failed)
    if not _acquire_download_slot(request_id):
        return False
    try:
        return _queue_next_release(request_db, request_id)
    except Exception as exc:
        logger.warning("Request #%s: release retry failed: %s", request_id, exc)
        return False
    finally:
        _release_download_slot(request_id)


def start_prerelease_download(request_db: RequestDB, user_db: UserDB, req: dict) -> None:
    """Start normal processing for an automatically approved canonical request."""
    request_id = req["id"]
    if not _acquire_download_slot(request_id):
        return

    def download() -> None:
        try:
            current = request_db.get_request(request_id)
            if not current or current["status"] != "approved":
                _release_download_slot(request_id)
                return
            enriched = _backfill_missing_metadata(request_db, request_id, current)
        except Exception:
            _release_download_slot(request_id)
            logger.exception("Unable to prepare auto-approved pre-release #%s", request_id)
            return
        # The normal worker releases the reserved slot in its finally block.
        _auto_download_request(request_db, user_db, request_id, enriched)

    try:
        threading.Thread(target=download, daemon=True, name=f"prerelease-download-{request_id}").start()
    except Exception:
        _release_download_slot(request_id)
        raise


_resume_lock = None  # held open for the process lifetime once taken


def resume_interrupted_requests(request_db: RequestDB, user_db: UserDB) -> None:
    """Restart requests that a Shelfmark restart left "approved" or "downloading".

    Their search thread or download task died with the old process, so they would
    otherwise sit in that state forever. A torrent already in the client is picked
    up again by the download handler instead of being added twice.
    """
    # Anything else that imports shelfmark.main (a one-off script, a second
    # worker) must not resume the same requests again: the first process to take
    # this lock owns resuming for its lifetime.
    global _resume_lock
    import fcntl
    import tempfile

    lock = open(os.path.join(tempfile.gettempdir(), "shelfmark-resume-requests.lock"), "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        lock.close()
        logger.info("Another Shelfmark process is resuming interrupted requests; skipping")
        return
    _resume_lock = lock

    # Snapshot both lists first: resuming an approved request makes it "downloading",
    # and listing that status afterwards would resume it a second time.
    interrupted = [
        (status, req)
        for status in ("approved", "downloading")
        for req in request_db.list_requests(status=status, limit=500, include_hidden_from_admin=True)
    ]
    # ponytail: resumes one request at a time; fine for a handful after a restart
    for status, req in interrupted:
        if req.get("canonical_request_id") is not None or not _acquire_download_slot(req["id"]):
            continue
        admin_id = req.get("approved_by")
        admin = user_db.get_user(user_id=admin_id) if admin_id else None
        logger.info("Request #%s was %s when Shelfmark restarted; resuming", req["id"], status)
        _auto_download_request(
            request_db, user_db, req["id"], req, admin_id, (admin or {}).get("username"), allow_mam=False
        )


def forget_release_retries(request_id: int) -> None:
    """Drop leftover retry candidates and failed release history once a request reaches a terminal state."""
    with _retry_lock:
        _release_retries.pop(request_id, None)
        _failed_release_ids.pop(request_id, None)


def _cancel_request_download(req: dict | None) -> None:
    """Stop the download of a request the admin just denied (best-effort).

    A search still running is stopped by _queue_next_release seeing the denial.
    Cancelling leaves a torrent in the client (it is only no longer imported).
    """
    if not req:
        return
    forget_release_retries(req.get("canonical_request_id") or req["id"])
    task_id = req.get("download_task_id")
    if not task_id:
        return
    try:
        from shelfmark.download import orchestrator as backend
        if backend.cancel_download(task_id):
            logger.info("Request #%s denied: cancelled download %s", req["id"], task_id)
    except Exception as exc:
        logger.warning("Request #%s denied but cancelling download %s failed: %s", req["id"], task_id, exc)


_BOOK_NUMBER = re.compile(r"(?:\bbook|#|\bvol(?:ume)?\.?)\s*0*(\d+)\b", re.IGNORECASE)


_EXTRA_WORDS = re.compile(r"\b(bonus chapter|bonus scene|sample|excerpt|preview|teaser|sneak peek)\b", re.I)


def _is_extra_release(book_title: str | None, release_title: str | None) -> bool:
    """'Bonus Chapter for Glow of the Everflame' is not the book, unless that's what was asked for."""
    return bool(_EXTRA_WORDS.search(release_title or "")) and not _EXTRA_WORDS.search(book_title or "")


_EDITION_TAGS = re.compile(r"\s*\[[^\]]*\]|,?\s*\(?\b\d+\s+of\s+\d+\b\)?", re.I)


def _strip_edition_tags(title: str) -> str:
    """'Dark Age, 3 of 3 [Dramatized Adaptation]: Red Rising 5' -> 'Dark Age: Red Rising 5'."""
    return _EDITION_TAGS.sub("", title or "").strip() or title


_SERIES_PREFIX = re.compile(r"^.*?\d+\s*:\s*")


def _release_starts_with_title(book_title: str | None, release_title: str | None) -> bool:
    """Looser check for Anna's Archive, whose titles carry series prefixes and junk suffixes.

    "Ariana Jones 1: Watch Your Back" and "The Book of Azrael (Gods & Monsters 1)" are the
    book; "Family of Liars: The Prequel to We Were Liars" is not "We Were Liars".
    """
    from shelfmark.core.audiobookshelf import _normalize

    want = _normalize(re.split(r"\s*(?:\(|:| - )", book_title or "")[0])
    if not want or not release_title:
        return False
    for candidate in (release_title, _SERIES_PREFIX.sub("", release_title)):
        got = _normalize(re.sub(r"--+|\u2014", " ", candidate))
        if got == want or got.startswith(want + " "):
            return True
    return False


def _release_matches_title(
    book_title: str | None,
    release_title: str | None,
    series_position: float | None = None,
    series_name: str | None = None,
) -> bool:
    """True when a release is the requested work, also trying both titles without subtitles."""
    from shelfmark.core.audiobookshelf import _normalize, _titles_match
    from shelfmark.core.search_plan import _SERIES_SUFFIX

    if not book_title or not release_title:
        return False
    # "The Ice Beyond (The Empress of Thorns Book 1)" is still "The Ice Beyond"
    release_title = _SERIES_SUFFIX.sub("", release_title) or release_title
    release_titles = {release_title}
    # "Riley Thorn and the Dead Guy Next Door" is "The Dead Guy Next Door" of the Riley Thorn series
    if series_name:
        prefix = re.match(rf"\s*{re.escape(_normalize(series_name))}\s+(?:and|in)\s+(.+)", _normalize(release_title))
        if prefix:
            release_titles.add(prefix.group(1))
    # "He Who Fights with Monsters - A LitRPG Adventure, Book 1" is still the book,
    # unless the subtitle names a different book of the series.
    for sep in (" - ", ":"):
        main, found, subtitle = release_title.partition(sep)
        numbers = {int(n) for n in _BOOK_NUMBER.findall(subtitle)}
        if found and (not numbers or numbers == {int(series_position or 1)}):
            release_titles.add(main)
    return any(
        _titles_match(t, r) for t in {book_title, book_title.split(":")[0]} for r in release_titles
    )


def _release_matches_author(book_authors: list[str] | None, release) -> bool:
    """False when the release names its author and none of the book's authors appear.

    "The Lost Library - A.M. Dean" is not Rebecca Stead and Wendy Mass's book.
    Checks the raw ABB title too, since its last " - " part can be the narrator.
    """
    from shelfmark.core.audiobookshelf import _normalize

    extra = release.extra or {}
    named = " ".join(filter(None, (extra.get("author"), extra.get("title_raw"))))
    if not named or not book_authors:
        return True
    words = set(re.findall(r"\w+", _normalize(named)))
    # Initials ("J.", "A.M.") are too common to count.
    return any(
        w in words for a in book_authors for w in re.findall(r"\w+", _normalize(a)) if len(w) > 2
    )


_PACK_WORDS = re.compile(
    r"\b(?:series|books|collection|box\s*set|omnibus|complete|saga|trilogy|duology)\b|\d+\s*-\s*\d+", re.IGNORECASE
)
_PACK_RANGE = re.compile(r"(\d+)\s*-\s*(\d+)")


def _release_is_series_pack(book, release) -> bool:
    """True for a multi-book release of the book's series that includes the book.

    "Riley Thorn Series 1 -4 - Lucy Score" holds book 1 of Riley Thorn. Only used when no
    release of the book itself was found.
    """
    from shelfmark.core.audiobookshelf import _normalize

    if not book.series_name or not release.title:
        return False
    title = _normalize(release.title)
    series = _normalize(re.sub(r"\bseries\b", "", book.series_name, flags=re.IGNORECASE))
    if not series or not re.search(rf"\b{re.escape(series)}\b", title) or not _PACK_WORDS.search(release.title):
        return False
    span = _PACK_RANGE.search(release.title)
    if span and book.series_position is not None:
        low, high = int(span.group(1)), int(span.group(2))
        if not low <= book.series_position <= high:
            return False
    return _release_matches_author(book.authors, release)


def find_release_candidates(
    book,
    content_type: str,
    excluded_ids: set[str],
    log_ref: str,
    allow_series_pack: bool | None = None,
    on_miss: Callable[[str, bool], None] | None = None,
) -> tuple[list[dict], str | None]:
    """Search every enabled source for `book`: the best few releases as queueable dicts,
    or ([], note) when nothing matched. `excluded_ids` are source_ids never to return.

    on_miss receives the public note and whether any source failed or returned partial results.
    allow_series_pack: None never falls back to series packs; True takes a pack of the
    book's series when no release of the book itself exists; False returns only the first
    eligible pack (series_pack=True) so the caller can offer it.
    """
    from dataclasses import asdict
    from itertools import zip_longest

    from shelfmark.core.search_plan import build_release_search_plan
    from shelfmark.release_sources import IncompleteResults, get_source, get_source_display_name, list_available_sources

    sources_to_search = [
        src["name"] for src in list_available_sources()
        if src["enabled"] and content_type in src["supported_content_types"]
    ]
    if not sources_to_search:
        return [], f"No {content_type} download sources are enabled. Check settings."

    def _search_all(manual_query=None):
        found = []
        for source_name in sources_to_search:
            try:
                source = get_source(source_name)
                plan = build_release_search_plan(book, manual_query=manual_query)
                results = source.search(book, plan, expand_search=True, content_type=content_type)
                if isinstance(results, IncompleteResults):
                    source_errors.append(source_name)
                found.extend(results)
            except Exception as e:
                logger.warning(f"Release search failed for {source_name} ({log_ref.lower()}): {e}")
                source_errors.append(source_name)
        return found

    source_errors = []
    searched_releases = _search_all()

    # ABB, Libgen and Z-Library match loosely (descriptions, title-only
    # fallback queries), so their top hits can be other books. Only grab the
    # requested title, by the requested author, from them.
    all_releases = [
        r for r in searched_releases
        if not _is_extra_release(book.title, r.title)
        and (_release_matches_title(book.title, r.title, book.series_position, book.series_name)
             or (r.source == "direct_download" and _release_starts_with_title(book.title, r.title)))
        and ((r.source == "direct_download" and getattr(book, "provider", None) != "manual")
             or _release_matches_author(book.authors, r))
    ]

    # No release of the book itself: take a pack of its series that contains it.
    series_pack = False
    if not all_releases and allow_series_pack is not None and content_type == "audiobook" and book.series_name:
        author = book.authors[0] if book.authors else ""
        pool = searched_releases + _search_all(f"{book.series_name} {author}".strip())
        all_releases = [
            r for r in pool if r.source != "direct_download" and _release_is_series_pack(book, r)
            and r.source_id and getattr(r, "seeders", None) not in (0, "0")
        ]
        series_pack = bool(all_releases)
        if series_pack and allow_series_pack:
            logger.info(
                "%s: no release of '%s' on its own; using series pack '%s'",
                log_ref, book.title, all_releases[0].title,
            )

    if not all_releases:
        searched = [get_source_display_name(s) for s in sources_to_search if s not in source_errors]
        if source_errors:
            failed = ", ".join(get_source_display_name(s) for s in dict.fromkeys(source_errors))
            note = f"Search failed on {failed}. Try again later."
            if searched:
                note = f"No match on {', '.join(searched)}. {note}"
        elif content_type == "audiobook":
            note = f"No automation resources found: no {', '.join(searched)} release matches '{book.title}'."
        else:
            note = f"Not found on {', '.join(searched)}. Book may not be available for download yet."
        if on_miss:
            on_miss(note, bool(source_errors))
        return [], note

    # Keep the best few releases (deduped by source_id) so a dead top hit doesn't
    # fail the whole download. Alternate sources so one source's dead top hits can't
    # use up every attempt, and skip excluded copies (already failed or delivered).
    by_source: dict[str, list] = {}
    for release in all_releases:
        by_source.setdefault(release.source, []).append(release)
    ordered = [r for group in zip_longest(*by_source.values()) for r in group if r is not None]
    candidates = []
    seen_source_ids = set(excluded_ids)
    for release in ordered:
        release_data = asdict(release)
        source_id = release_data.get("source_id", "")
        if source_id in seen_source_ids:
            continue
        seen_source_ids.add(source_id)
        release_data["author"] = book.authors[0] if book.authors else None
        release_data["year"] = str(book.publish_year) if book.publish_year else None
        release_data["preview"] = book.cover_url
        release_data["content_type"] = content_type
        release_data["series_name"] = book.series_name
        release_data["series_position"] = book.series_position
        release_data["series_pack"] = series_pack
        release_data["isbn"] = book.isbn_13 or book.isbn_10 or None
        candidates.append(release_data)
        if (series_pack and not allow_series_pack) or len(candidates) >= _MAX_RELEASE_ATTEMPTS:
            break
    return candidates, None


def _auto_download_request(
    request_db: RequestDB,
    user_db: UserDB,
    request_id: int,
    req: dict,
    admin_user_id: int | None = None,
    admin_username: str | None = None,
    allow_series_pack: bool = False,
    allow_mam: bool = True,
) -> None:
    """Search for and queue a download for an approved request.

    Runs in a background thread. Updates the request status to
    'downloading' or 'failed' depending on the outcome. A series pack is only
    downloaded with allow_series_pack (the admin accepted the offer); otherwise
    it is offered to the admin and the request waits as 'failed'.
    """
    def _safe_update_status(status: str, **kwargs) -> None:
        _set_request_status(request_db, user_db, request_id, status, **kwargs)

    try:
        from shelfmark.download import orchestrator as backend
        from shelfmark.metadata_providers import (
            BookMetadata,
            get_provider,
            is_provider_registered,
            get_provider_kwargs,
        )

        mam.tracker.reviews.invalidate(str(request_id))
        provider_name = req.get("provider")
        provider_id = req.get("provider_id")

        book = None
        if provider_name and provider_id and is_provider_registered(provider_name):
            try:
                prov = get_provider(provider_name, **get_provider_kwargs(provider_name))
                book = prov.get_book(provider_id)
            except Exception:
                if not req.get("is_manual_request"):
                    raise
                logger.warning("Request #%s: provider lookup failed, using manual entry", request_id)

        if not book:
            if not req.get("is_manual_request") or not req.get("title"):
                _safe_update_status("failed", admin_note="Metadata lookup failed — could not identify book.")
                return
            logger.info("Request #%s: searching releases using manual title and author", request_id)
            book = BookMetadata(
                provider="manual", provider_id=str(request_id), title=req["title"],
                authors=[req["author"]] if req.get("author") else [],
                isbn_10=req.get("isbn_10"), isbn_13=req.get("isbn_13"),
                cover_url=req.get("cover_url"), series_name=req.get("series_name"),
                series_position=req.get("series_position"),
            )

        content_type = req.get("content_type", "ebook")

        # "Iron Gold (1 of 2) [Dramatized Adaptation]" is an audio edition's title; search
        # for the book itself, and drop that edition's ISBN so it isn't written into the EPUB.
        edition_isbns: set = set()
        clean_title = _strip_edition_tags(book.title)
        if clean_title != book.title:
            logger.info("Request #%s: searching '%s' instead of '%s'", request_id, clean_title, book.title)
            edition_isbns = {book.isbn_13, book.isbn_10, req.get("isbn_13"), req.get("isbn_10")}
            book.title = clean_title
            book.isbn_13 = book.isbn_10 = None

        if content_type == "ebook" and not req.get("prefer_alternate_version"):
            try:
                owned = calibre_library.find_match(book.title, book.authors[0] if book.authors else (req.get("author") or ""))
            except Exception as e:
                logger.warning(f"Calibre check failed for request #{request_id}: {e}")
                owned = None
            if owned:
                note = f"Already in the Ebooks library as '{owned['title']}'"
                logger.info("Request #%s: %s; not downloading", request_id, note)
                _safe_update_status("fulfilled", admin_note=note)
                return

        # The book may have reached Audiobookshelf since it was requested, or been missed
        # at request time. Don't download it twice unless another version was asked for.
        if content_type == "audiobook" and not req.get("prefer_alternate_version"):
            try:
                abs_client.refresh()
                author = book.authors[0] if book.authors else (req.get("author") or "")
                owned = abs_client.find_match(book.title, author) or abs_client.find_match(req.get("title") or "", author)
            except Exception as e:
                logger.warning(f"ABS check failed for request #{request_id}: {e}")
                owned = None
            if owned:
                note = f"Already in Audiobookshelf as '{owned['title']}'"
                logger.info("Request #%s: %s; not downloading", request_id, note)
                # Suppress the generic "Book Available" Discord post since _notify_admin sends the specific alert.
                _safe_update_status("fulfilled", admin_note=note, notify_discord=False)
                _notify_admin(req, user_db, "already_exists", "Audiobook Already Exists", note, pushover=False)
                return

        with _retry_lock:
            failed_ids = set(_failed_release_ids.get(request_id, ()))

        # No primary sources enabled means no callback and no private lookup.
        search_incomplete = True

        def on_miss(note: str, incomplete: bool) -> None:
            nonlocal search_incomplete
            search_incomplete = incomplete
            if not allow_mam or allow_series_pack or failed_ids:
                return
            owner = mam.account()
            if not owner or _get_auth_mode() != "builtin":
                return
            admin = user_db.get_user(user_id=owner.admin_id)
            current = request_db.get_request(request_id)
            if (not admin or admin.get("role") != "admin" or not current
                    or current.get("status") != "approved" or current.get("canonical_request_id") is not None):
                return
            logger.info("Request #%s: starting secondary search", request_id)
            mam.tracker.prepare_review(owner, current, note)

        candidates, note = find_release_candidates(
            book, content_type, failed_ids, f"Request #{request_id}",
            allow_series_pack=allow_series_pack,
            on_miss=on_miss,
        )
        if note:
            _safe_update_status("failed", admin_note=note, search_failed=True, search_incomplete=search_incomplete)
            return
        if candidates and candidates[0]["series_pack"] and not allow_series_pack:
            pack = candidates[0]
            note = f"Not available on its own. Series pack available: '{pack['title']}'" + (
                f" ({pack['size']})" if pack.get("size") else ""
            )
            logger.info("Request #%s: %s; waiting for the admin", request_id, note)
            _safe_update_status("failed", admin_note=note, series_pack_offer=pack["title"])
            _notify_admin(req, user_db, "series_pack", "Series Pack Available", note + ". Grab it from the requests page.")
            return
        for release_data in candidates:
            release_data["isbn"] = release_data["isbn"] or next(
                (i for i in (req.get("isbn_13"), req.get("isbn_10")) if i and i not in edition_isbns), None
            )

        with _retry_lock:
            _release_retries[request_id] = {
                "candidates": candidates,
                "admin_user_id": admin_user_id,
                "admin_username": admin_username,
                "user_db": user_db,
                "attempted": 0,
            }

        if not _queue_next_release(request_db, request_id):
            _safe_update_status("failed", admin_note="Failed to queue download")
            logger.warning(f"Request #{request_id}: no release could be queued")

    except Exception as e:
        logger.error(f"Auto-download error for request #{request_id}: {e}")
        try:
            _safe_update_status("failed", admin_note=f"Error: {e}")
        except Exception:
            pass
    finally:
        _release_download_slot(request_id)
