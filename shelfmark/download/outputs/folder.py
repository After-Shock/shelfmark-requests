from __future__ import annotations

from pathlib import Path
from threading import Event
from typing import Any, Optional, List

import shelfmark.core.config as core_config
from shelfmark.core.logger import setup_logger
from shelfmark.core.models import DownloadTask
from shelfmark.core.utils import is_audiobook as check_audiobook
from shelfmark.download.staging import STAGE_NONE

logger = setup_logger(__name__)

FOLDER_OUTPUT_MODE = "folder"


def _format_op_counts(op_counts: dict[str, int]) -> str:
    parts = [f"{op}={count}" for op, count in op_counts.items() if count]
    return ", ".join(parts) if parts else "none"


def process_folder_output(
    temp_file: Path,
    task: DownloadTask,
    cancel_flag: Event,
    status_callback,
) -> Optional[str]:
    """Post-process download to the configured folder destination."""
    from shelfmark.download.postprocess.pipeline import (
        CustomScriptContext,
        CustomScriptTransferSummary,
        cleanup_output_staging,
        get_final_destination,
        is_torrent_source,
        log_plan_steps,
        prepare_output_files,
        maybe_run_custom_script,
        record_step,
        transfer_book_files,
        validate_destination,
    )
    from shelfmark.download.postprocess.policy import get_file_organization

    destination = get_final_destination(task)
    if not validate_destination(destination, status_callback):
        return None

    organization_mode = get_file_organization(check_audiobook(task.content_type))
    prepared = prepare_output_files(
        temp_file,
        task,
        output_mode=FOLDER_OUTPUT_MODE,
        status_callback=status_callback,
        destination=destination,
    )
    if not prepared or not prepared.output_plan.transfer_plan:
        return None

    transfer_plan = prepared.output_plan.transfer_plan
    staged = prepared.output_plan.stage_action != STAGE_NONE
    steps: List[Any] = []
    if staged:
        step_name = f"stage_{prepared.output_plan.stage_action}"
        record_step(steps, step_name, source=str(temp_file), dest=str(prepared.output_plan.staging_dir))

    # A staged transfer must use the working path, never the torrent original.
    use_hardlink = transfer_plan.use_hardlink and not staged
    source_path = transfer_plan.source_path if use_hardlink else prepared.working_path
    is_torrent = is_torrent_source(source_path, task)

    usenet_action = core_config.config.get("PROWLARR_USENET_ACTION", "move")
    is_usenet = task.source == "prowlarr" and not task.original_download_path

    # For external usenet downloads, always copy from the client path.
    # "Move" is implemented as a client-side cleanup after import.
    preserve_source = is_usenet

    copy_for_label = is_torrent or preserve_source or staged

    if cancel_flag.is_set():
        logger.info("Task %s: cancelled before final transfer", task.task_id)
        cleanup_output_staging(
            prepared.output_plan,
            prepared.working_path,
            task,
            prepared.cleanup_paths,
        )
        return None

    if use_hardlink:
        op_label = "Hardlinking"
    elif is_usenet and usenet_action == "move" and not staged:
        # Presented as a move, but implemented as copy + client cleanup.
        op_label = "Moving"
    elif copy_for_label:
        op_label = "Copying"
    else:
        op_label = "Moving"

    status_callback("resolving", f"{op_label} file")
    record_step(
        steps,
        "transfer",
        op=op_label.lower(),
        source=str(source_path),
        dest=str(destination),
        hardlink=use_hardlink,
        torrent=copy_for_label,
    )
    if staged:
        record_step(steps, "cleanup_staging", path=str(prepared.working_path))
    log_plan_steps(task.task_id, steps)

    final_paths, error, op_counts = transfer_book_files(
        prepared.files,
        destination=destination,
        task=task,
        use_hardlink=use_hardlink,
        is_torrent=is_torrent,
        preserve_source=preserve_source,
        organization_mode=organization_mode,
    )

    if error:
        logger.warning("Task %s: transfer failed: %s", task.task_id, error)
        status_callback("error", error)
        return None

    logger.info(
        "Task %s: transferred %d file(s) to %s (ops: %s)",
        task.task_id,
        len(final_paths),
        destination,
        _format_op_counts(op_counts),
    )
    if use_hardlink and op_counts.get("copy", 0):
        logger.warning(
            "Task %s: hardlink requested but %d of %d file(s) copied (fallback)",
            task.task_id,
            op_counts.get("copy", 0),
            len(final_paths),
        )

    if task.isbn:
        from shelfmark.download.postprocess.epub import embed_isbn

        for path in final_paths:
            if path.suffix.lower() != ".epub":
                continue
            try:
                if embed_isbn(path, task.isbn):
                    logger.info("Task %s: wrote ISBN %s into %s", task.task_id, task.isbn, path.name)
            except Exception as e:
                logger.warning("Task %s: could not write ISBN into %s: %s", task.task_id, path.name, e)

    script_context = CustomScriptContext(
        task=task,
        phase="post_transfer",
        output_mode=FOLDER_OUTPUT_MODE,
        organization_mode=organization_mode,
        destination=destination,
        final_paths=final_paths,
        transfer=CustomScriptTransferSummary(
            op_counts=op_counts,
            use_hardlink=use_hardlink,
            is_torrent=is_torrent,
            preserve_source=preserve_source,
        ),
    )

    if not maybe_run_custom_script(script_context, status_callback=status_callback, steps=steps):
        cleanup_output_staging(
            prepared.output_plan,
            prepared.working_path,
            task,
            prepared.cleanup_paths,
        )
        return None

    cleanup_output_staging(
        prepared.output_plan,
        prepared.working_path,
        task,
        prepared.cleanup_paths,
    )

    message = "Complete" if len(final_paths) == 1 else f"Complete ({len(final_paths)} files)"
    status_callback("complete", message)

    return str(final_paths[0])
