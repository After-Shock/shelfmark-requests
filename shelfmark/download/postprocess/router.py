"""Validate the search mode and dispatch completed downloads to folder processing."""

from __future__ import annotations

from pathlib import Path
from threading import Event
from typing import Optional

from shelfmark.core.logger import setup_logger
from shelfmark.core.models import DownloadTask, SearchMode

logger = setup_logger(__name__)


def post_process_download(
    temp_file: Path,
    task: DownloadTask,
    cancel_flag: Event,
    status_callback,
) -> Optional[str]:
    """Process a completed download for its configured destination."""

    if task.search_mode is None:
        logger.warning(
            "Task %s: missing search_mode; defaulting to Direct mode behavior",
            task.task_id,
        )
    elif task.search_mode not in (SearchMode.DIRECT, SearchMode.UNIVERSAL):
        logger.warning(
            "Task %s: invalid search_mode=%s; defaulting to Direct mode behavior",
            task.task_id,
            task.search_mode,
        )

    from shelfmark.download.outputs.folder import process_folder_output

    logger.info("Task %s: using output mode folder", task.task_id)
    return process_folder_output(temp_file, task, cancel_flag, status_callback)
