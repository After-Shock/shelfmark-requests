"""Report triage and status transitions (the fixers themselves land in later tasks)."""

import json
import os
import shutil
import threading
from pathlib import Path
from typing import Optional

from shelfmark.core import report_db
from shelfmark.core.audiobookshelf import abs_client, local_path_for, local_root_for
from shelfmark.core.logger import setup_logger
from shelfmark.core.models import QueueStatus
from shelfmark.core.request_routes import _send_pushover, find_release_candidates
from shelfmark.core.user_db import UserDB

logger = setup_logger(__name__)
_request_db = None
_user_db: Optional[UserDB] = None

_PUSH_HEADINGS = {
    "needs_action": "Report Needs Manual Action",
    "awaiting_approval": "Report Fix Ready to Approve",
}
_METADATA_TYPES = ("wrong_cover", "wrong_details")
# report_id -> {"candidates": untried release dicts, "staging": str}. In memory only:
# a restart loses it, and fail_interrupted_fixes hands those reports to the admin.
_fixes: dict[int, dict] = {}
_fixes_lock = threading.Lock()
_report_locks: dict[int, threading.Lock] = {}
_report_locks_guard = threading.Lock()


def _report_lock(report_id: int) -> threading.Lock:
    """Return a per-report mutex serializing swap, undo, and dismiss operations."""
    with _report_locks_guard:
        lock = _report_locks.get(report_id)
        if lock is None:
            lock = threading.Lock()
            _report_locks[report_id] = lock
        return lock


def init(request_db, user_db) -> None:
    global _request_db, _user_db
    _request_db, _user_db = request_db, user_db


_METADATA_KEYS = ("title", "subtitle", "description", "genres", "publishedYear", "publisher",
                  "isbn", "asin", "language", "narrators")


def _broadcast_report_update(report: dict) -> None:
    try:
        from shelfmark.api.websocket import ws_manager

        if ws_manager and ws_manager.is_enabled():
            ws_manager.broadcast_report_update({"id": report["id"], "status": report["status"]})
    except Exception:
        pass


def set_report_status(report_id: int, status: str, note: Optional[str] = None, push: bool = True) -> dict:
    """Move a report to `status`; the single place that decides when the admin gets a push.

    push=False when the admin caused the change themselves.
    A dismissed report cannot be resurrected by a background worker.
    """
    if status != "dismissed":
        current = report_db.get_report(_request_db, report_id)
        if current and current["status"] == "dismissed":
            return current
    report = report_db.update_report(_request_db, report_id, status=status, resolution_note=note)
    _broadcast_report_update(report)
    heading = _PUSH_HEADINGS.get(status) if push else None
    if heading:
        problem = report["problem_type"].replace("_", " ")
        _send_pushover(
            {"id": report_id, "title": report["title"], "author": report["author"],
             "content_type": report["content_type"], "user_id": report["created_by"]},
            _user_db, heading, f"{problem}: {note}" if note else problem,
        )
    return report


def _deliveries(request_db, report: dict) -> list[dict]:
    """What Shelfmark delivered for this item: by item key, plus by the linked request.

    Deliveries are keyed by the request's title/author, reports by the library item's,
    so the key alone can miss a delivery.
    """
    rows = {d["id"]: d for d in report_db.deliveries_for_key(request_db, report["item_key"])}
    rows.update((d["id"], d) for d in report_db.deliveries_for_request(request_db, report["request_id"]))
    return sorted(rows.values(), key=lambda d: (d["delivered_at"] or "", d["id"]), reverse=True)


def _load_book(provider: str, provider_id: str):
    from shelfmark.metadata_providers import get_provider, get_provider_kwargs, is_provider_registered

    if not is_provider_registered(provider):
        return None
    return get_provider(provider, **get_provider_kwargs(provider)).get_book(provider_id)


def _fix_dirs(item_path: str, report_id: int) -> tuple[Path, Path]:
    """(staging, archive) beside the library folder, on the same filesystem, outside every ABS root."""
    root = local_root_for(item_path)
    if root is None:
        raise ValueError(f"Audiobookshelf path is not mapped in ABS_PATH_MAPPINGS: {item_path}")
    parent = root.parent
    return parent / ".shelfmark-staging" / str(report_id), parent / ".shelfmark-replaced" / str(report_id)


def _audio_dir(staging: Path) -> Optional[Path]:
    """The folder holding every staged audio file (the common parent), or None without audio."""
    from shelfmark.download.postprocess.policy import get_supported_audiobook_formats

    exts = {f".{e}" for e in get_supported_audiobook_formats()}
    parents = [str(f.parent) for f in staging.rglob("*") if f.is_file() and f.suffix.lower() in exts]
    return Path(os.path.commonpath(parents)) if parents else None


def start_file_fix(request_db, user_db, report_id: int) -> None:
    """Re-download the reported audiobook into staging; admin approves before swapping in."""
    report = report_db.get_report(request_db, report_id)
    item = abs_client.get_item(report["library_item_id"])
    if not item:
        set_report_status(report_id, "needs_action", "No longer in Audiobookshelf")
        return
    if item.get("isFile"):
        set_report_status(report_id, "needs_action", "Single-file audiobook; replace it by hand")
        return
    if local_path_for(item.get("path") or "") is None:
        set_report_status(report_id, "needs_action", "Shelfmark can't replace files in this library")
        return
    provider, provider_id = report["provider"], report["provider_id"]
    if not (provider and provider_id) and report["request_id"]:
        req = request_db.get_request(report["request_id"]) or {}
        provider, provider_id = req.get("provider"), req.get("provider_id")
    book = _load_book(provider, provider_id) if provider and provider_id else None
    if not book:
        set_report_status(report_id, "needs_action", "No book details to search with")
        return

    deliveries = _deliveries(request_db, report)
    excluded = {d["release_id"] for d in deliveries if d["release_id"]}
    candidates, note = find_release_candidates(book, "audiobook", excluded, f"Report #{report_id}")
    if report["problem_type"] == "broken_file" and deliveries:
        # The same source likely serves the same broken rip again.
        candidates.sort(key=lambda c: c.get("source") == deliveries[0]["source"])
    staging, _ = _fix_dirs(item["path"], report_id)
    with _fixes_lock:
        _fixes[report_id] = {"candidates": candidates, "staging": str(staging)}
    if not _queue_next(report_id):
        set_report_status(report_id, "needs_action", note or "No release could be queued")


def _queue_next(report_id: int) -> bool:
    """Queue the report's next untried candidate; False when none is left."""
    from shelfmark.download import orchestrator as backend

    while True:
        with _fixes_lock:
            state = _fixes.get(report_id)
            if not state or not state["candidates"]:
                _fixes.pop(report_id, None)
                return False
            release = state["candidates"].pop(0)
            staging = Path(state["staging"])
        # Each attempt gets a fresh numbered subfolder, so a failed attempt's leftovers are
        # never verified or swapped in. Numbering skips folders left by earlier attempts.
        attempt = next(staging / str(n) for n in range(1, 10_000) if not (staging / str(n)).exists())
        attempt.mkdir(parents=True)
        report = report_db.get_report(_request_db, report_id)
        if report["status"] == "dismissed":
            with _fixes_lock:
                _fixes.pop(report_id, None)
            return True  # nothing more to do; don't hand it back to the admin
        # Recorded before queueing: the task can end before queue_release returns, and
        # on_fix_task_terminal only acts on the report's current task.
        report_db.update_report(_request_db, report_id, auto_attempted=1, task_id=release.get("source_id", ""))
        if report["status"] != "fixing":
            set_report_status(report_id, "fixing")
        try:
            ok, error = backend.queue_release(
                release, priority=0, output_args={"destination": str(attempt), "report_id": report_id},
            )
        except Exception as e:
            ok, error = False, e
        if ok:
            break
        # Same as a download that errored: move on to the next release.
        logger.warning("Report #%s: failed to queue release %s: %s", report_id, release.get("source_id"), error)
    logger.info("Report #%s: re-download queued (task=%s)", report_id, release.get("source_id"))
    return True


def on_fix_task_terminal(task, status) -> None:
    """A fix download ended: try the next release, hand it to the admin, or swap it in."""
    report_id = task.output_args["report_id"]
    try:
        report = report_db.get_report(_request_db, report_id)
        if not report or report["status"] != "fixing" or report["task_id"] != task.task_id:
            return  # superseded, dismissed or already handled; a staged copy stays in staging
        if status == QueueStatus.CANCELLED:
            with _fixes_lock:
                _fixes.pop(report_id, None)
            set_report_status(report_id, "needs_action", "Fix download was cancelled")
            return
        if status == QueueStatus.ERROR:
            if not _queue_next(report_id):
                set_report_status(report_id, "needs_action", "The replacement download failed")
            return
        if status != QueueStatus.COMPLETE:
            return
        with _fixes_lock:
            _fixes.pop(report_id, None)
        staged = task.output_args["destination"]
        if _audio_dir(Path(staged)) is None:
            set_report_status(report_id, "needs_action", "The downloaded copy has no audio files")
            return
        # Always wait for one-tap admin approval before modifying library files on disk.
        report_db.update_report(_request_db, report_id, undo_json=json.dumps({"staged": staged}))
        set_report_status(report_id, "awaiting_approval")
    except Exception as e:
        logger.exception("Report #%s: handling download %s failed", report_id, task.task_id)
        set_report_status(report_id, "needs_action", f"Automatic fix failed: {str(e)[:100]}")


def swap_in(request_db, report: dict) -> None:
    """Archive the library copy and put the staged one at exactly its path. Never deletes.

    The staged copy is the completed attempt's folder recorded in undo_json["staged"].
    """
    report_id = report["id"]
    with _report_lock(report_id):
        _swap_in_locked(request_db, report)


def _swap_in_locked(request_db, report: dict) -> None:
    report_id = report["id"]
    item = abs_client.get_item(report["library_item_id"])
    if not item:
        set_report_status(report_id, "needs_action", "The library item no longer exists")
        return
    if item.get("isFile"):
        set_report_status(report_id, "needs_action", "Single-file audiobook; replace it by hand")
        return
    old = local_path_for(item.get("path") or "")
    _, archive_dir = _fix_dirs(item["path"], report_id) if old else (None, None)
    staged = Path(json.loads(report.get("undo_json") or "{}").get("staged") or "")
    new = _audio_dir(staged) if staged.is_absolute() and staged.is_dir() else None
    if not old or not old.is_dir() or new is None:
        set_report_status(report_id, "needs_action", "Nothing to swap: library folder or staged copy missing")
        return
    if report_db.get_report(request_db, report_id)["status"] == "dismissed":
        logger.info("Report #%s: dismissed before the swap; staged copy left in staging", report_id)
        return
    archived = archive_dir / old.name
    if archived.exists():
        set_report_status(report_id, "needs_action", f"{archived} already exists")
        return
    archive_dir.mkdir(parents=True, exist_ok=True)

    # os.replace only renames (same filesystem), so neither move can leave a half-copied folder.
    os.replace(old, archived)
    try:
        os.replace(new, old)
    except Exception as e:
        try:
            os.replace(archived, old)
        except Exception:
            logger.critical("Report #%s: swap AND rollback failed; old copy is at %s", report_id, archived)
            set_report_status(report_id, "needs_action", f"Swap failed ({e}); old copy left at {archived}")
            return
        logger.exception("Report #%s: swap failed, old copy restored", report_id)
        set_report_status(report_id, "needs_action", f"Swap failed, nothing changed: {str(e)[:100]}")
        return

    # First, before anything else can fail: the staged folder is gone, so undo must point here.
    report_db.update_report(request_db, report_id, undo_json=json.dumps(
        {"archived": str(archived), "placed": str(old)}))
    logger.info("Report #%s: replaced %s (old copy in %s)", report_id, old, archived)
    from shelfmark.download import orchestrator as backend
    from shelfmark.download.clients import base_handler

    task_id = report["task_id"]
    task = backend.book_queue.get_task(task_id) if task_id else None
    try:
        abs_client.scan_libraries()
        report_db.record_delivery(
            request_db, report_id=report_id, source=getattr(task, "source", None),
            release_id=task_id, release_title=getattr(task, "title", None),
            format=getattr(task, "format", None), final_path=str(old), library="abs",
            library_item_id=report["library_item_id"], item_key=report["item_key"],
        )
    except Exception as e:
        logger.warning("Report #%s: swapped, but rescan/delivery record failed: %s", report_id, e)
    set_report_status(report_id, "fixed")

    if task_id:
        base_handler.release_fix_torrent(task_id, report["title"], report["author"])


_interrupted_lock = None  # held open for the process lifetime once taken


def fail_interrupted_fixes(request_db) -> None:
    """A restart kills fix downloads and their retry state: hand those reports to the admin."""
    # Like resume_interrupted_requests: only the first process importing main owns this,
    # so a one-off script can't fail the live process's running fixes.
    global _interrupted_lock
    import fcntl
    import tempfile

    lock = open(os.path.join(tempfile.gettempdir(), "shelfmark-interrupted-fixes.lock"), "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        lock.close()
        return
    _interrupted_lock = lock
    for report in report_db.list_reports(request_db, statuses=["open", "fixing"]):
        set_report_status(report["id"], "needs_action", "Interrupted by a restart")


def fix_metadata(request_db, report_id: int) -> None:
    """Fix a wrong cover or wrong details in ABS. Works from open or awaiting_approval."""
    try:
        _fix_metadata(request_db, report_id)
    except Exception as e:
        logger.exception("Report #%s: metadata fix failed", report_id)
        set_report_status(report_id, "needs_action", f"Automatic fix failed: {str(e)[:100]}")


def _fix_metadata(request_db, report_id: int) -> None:
    report = report_db.get_report(request_db, report_id)
    item = abs_client.get_item(report["library_item_id"]) if report["library_item_id"] else None
    if not item:
        set_report_status(report_id, "needs_action", "No longer in Audiobookshelf")
        return
    media = item.get("media") or {}
    meta = media.get("metadata") or {}
    cover_path = media.get("coverPath")
    is_cover = report["problem_type"] == "wrong_cover"

    # ABS overwrites the cover file when it sets a new one, so keep a copy first.
    backup = None
    local = local_path_for(cover_path) if is_cover and cover_path else None
    if local and local.is_file():
        _, archive = _fix_dirs(item["path"], report_id)
        archive.mkdir(parents=True, exist_ok=True)
        backup = archive / f"cover{local.suffix}"
        shutil.copy2(local, backup)
    # Everything a match can overwrite, saved before any ABS write so undo works even if the
    # write half-fails. Authors/series go back as ABS's PATCH expects them.
    snapshot = {k: meta.get(k) for k in _METADATA_KEYS}
    snapshot["authors"] = [{"name": a["name"]} for a in meta.get("authors") or []]
    snapshot["series"] = [{"name": s["name"], "sequence": s.get("sequence")} for s in meta.get("series") or []]
    report_db.update_report(request_db, report_id, auto_attempted=1, undo_json=json.dumps({
        "cover_path": cover_path, "cover_backup": str(backup) if backup else None, "metadata": snapshot,
    }))

    provider, provider_id = report["provider"], report["provider_id"]
    req = request_db.get_request(report["request_id"]) if report["request_id"] else None
    if not (provider and provider_id) and req:
        provider, provider_id = req.get("provider"), req.get("provider_id")
    book = _load_book(provider, provider_id) if provider and provider_id else None
    if is_cover:
        new_cover = getattr(book, "cover_url", None)
        seen = (req or {}).get("cover_url")
        if new_cover and not (req and new_cover == seen):
            abs_client.set_cover_url(item["id"], new_cover)
        else:
            updated = abs_client.match_item(
                item["id"], report["title"], report["author"],
                override_details=False, override_cover=True,
            )
            if updated is False:
                set_report_status(report_id, "needs_action", "Audiobookshelf found no matching cover")
                return
        set_report_status(report_id, "fixed", "Cover updated")
    else:
        # The item's own title/author are the wrong ones; match on what was asked for.
        book_authors = getattr(book, "authors", None) or []
        if req and req.get("title"):
            title, author = req["title"], req.get("author") or ""
        elif getattr(book, "title", None):
            title, author = book.title, book_authors[0] if book_authors else ""
        else:
            title, author = report["title"], report["author"]
        updated = abs_client.match_item(
            item["id"], title, author,
            override_details=True, override_cover=False,
        )
        if updated is False:
            set_report_status(report_id, "needs_action", "Audiobookshelf found no matching book")
            return
        set_report_status(report_id, "fixed", "Details updated")


def undo(request_db, report_id: int) -> None:
    """Reverse a fix recorded in undo_json; never deletes, never raises."""
    try:
        note = _undo(request_db, report_id)
        set_report_status(report_id, "needs_action", note, push=False)
    except Exception as e:
        logger.exception("Report #%s: undo failed", report_id)
        set_report_status(report_id, "needs_action", f"Undo failed: {str(e)[:100]}", push=False)


def _undo(request_db, report_id: int) -> str:
    with _report_lock(report_id):
        return _undo_locked(request_db, report_id)


def _undo_locked(request_db, report_id: int) -> str:
    report = report_db.get_report(request_db, report_id)
    data = json.loads(report.get("undo_json") or "{}")
    if data.get("undone"):
        return "Nothing to undo"
    done = lambda: report_db.update_report(  # noqa: E731
        request_db, report_id, undo_json=json.dumps({**data, "undone": True}))
    if "archived" in data:
        placed, archived = Path(data["placed"]), Path(data["archived"])
        missing = [n for n, p in (("archived copy", archived), ("library folder", placed)) if not p.exists()]
        if missing:
            return f"Undo not possible: {' and '.join(missing)} missing"
        undo_dir = archived.parent / next(f"undo-{n}" for n in range(1, 10_000)
                                          if not (archived.parent / f"undo-{n}").exists())
        undo_dir.mkdir()
        os.replace(placed, undo_dir / placed.name)
        try:
            os.replace(archived, placed)
        except Exception:
            os.replace(undo_dir / placed.name, placed)  # leave the library as it was
            raise
        done()
        try:
            abs_client.scan_libraries()
        except Exception:
            logger.exception("Report #%s: undone, but rescan failed", report_id)
            return "Undone; library rescan failed"
        return "Undone by admin"
    if "cover_path" in data:
        note = "Undone by admin"
        if report["problem_type"] == "wrong_cover":
            backup, cover_path = data.get("cover_backup"), data.get("cover_path")
            local = local_path_for(cover_path) if cover_path else None
            if backup and local and Path(backup).is_file():
                shutil.copy2(backup, local)
                abs_client.set_cover_path(report["library_item_id"], cover_path)
            else:
                note += "; the old cover could not be kept"
        if data.get("metadata"):
            abs_client.update_metadata(report["library_item_id"], data["metadata"])
        done()
        return note
    return "Nothing to undo"


def triage(request_db, user_db, report_id: int) -> None:
    try:
        _triage(request_db, user_db, report_id)
    except Exception as e:
        logger.exception("Report %s triage failed", report_id)
        set_report_status(report_id, "needs_action", f"Automatic check failed: {str(e)[:100]}")


def _triage(request_db, user_db, report_id: int) -> None:
    report = report_db.get_report(request_db, report_id)
    if report is None:
        return
    key, problem = report["item_key"], report["problem_type"]
    if report["content_type"] == "ebook":
        set_report_status(report_id, "needs_action", "Ebook fixes aren't automatic yet")
    elif problem == "other":
        set_report_status(report_id, "needs_action")
    elif report_db.had_auto_attempt(request_db, key, problem):
        set_report_status(report_id, "needs_action", "Already tried automatically once")
    elif problem in _METADATA_TYPES:
        if _deliveries(request_db, report):
            fix_metadata(request_db, report_id)
        else:
            report_db.update_report(
                request_db, report_id,
                undo_json=json.dumps({"action": problem, "item_id": report["library_item_id"]}),
            )
            set_report_status(report_id, "awaiting_approval")
    else:
        item = abs_client.get_item(report["library_item_id"]) if report["library_item_id"] else None
        if not item or local_path_for(item.get("path") or "") is None:
            set_report_status(report_id, "needs_action", "Shelfmark can't replace files in this library")
        else:
            start_file_fix(request_db, user_db, report_id)
