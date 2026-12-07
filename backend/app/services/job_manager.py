"""Asynchronous review job orchestration.

Pipeline: clone -> detect -> analyze -> chunked AI review -> report -> persist
-> cleanup. Status transitions are written to the DB so clients can poll or
subscribe via SSE.
"""
from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime, timezone
from typing import Optional

from .. import db
from ..models import ReviewStatus, redact_url
from . import repository_service
from .ai_review_engine import AIReviewEngine
from .file_scanner import build_chunks, project_tree, scan_files
from .project_analyzer import (detect_frameworks, detect_languages,
                               detect_package_manager, detect_project_type)

log = logging.getLogger(__name__)

_engine: Optional[AIReviewEngine] = None
_tasks: set[asyncio.Task] = set()


def _now() -> str:
    """Current UTC time as an ISO 8601 string."""
    return datetime.now(timezone.utc).isoformat()


def get_engine() -> AIReviewEngine:
    """Lazily build and cache the shared AI review engine."""
    global _engine
    if _engine is None:
        _engine = AIReviewEngine()
    return _engine


async def submit_review(repo_url: str, branch: Optional[str], token: Optional[str],
                        rules_text: str = "") -> str:
    """Create the job row and kick off the review as a background task."""
    review_id = uuid.uuid4().hex
    await db.insert_review(review_id, redact_url(repo_url), branch,
                           ReviewStatus.QUEUED.value, _now())
    task = asyncio.create_task(_run_review(review_id, repo_url, branch, token, rules_text))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
    return review_id


async def _run_review(review_id: str, repo_url: str, branch: Optional[str],
                      token: Optional[str], rules_text: str = "") -> None:
    # Full pipeline: clone -> detect -> analyze -> AI review -> report -> save.
    workspace = None
    try:
        await db.update_status(review_id, ReviewStatus.CLONING.value, 0.05, "Cloning repository")
        workspace = await repository_service.clone_repository(repo_url, branch, token)
        del token  # token no longer needed anywhere past the clone

        await db.update_status(review_id, ReviewStatus.DETECTING.value, 0.12, "Detecting languages")
        files = scan_files(workspace)
        languages = detect_languages(files, workspace)
        frameworks = detect_frameworks(workspace)
        project_type = detect_project_type(frameworks, languages)
        package_managers = detect_package_manager(workspace)

        await db.update_status(review_id, ReviewStatus.ANALYZING.value, 0.18, "Analyzing project")
        tree = project_tree(workspace)
        chunks = build_chunks(files, workspace)
        project_context = (
            f"Repository: {redact_url(repo_url)}\n"
            f"Project type: {project_type}\n"
            f"Frameworks: {', '.join(frameworks) or 'unknown'}\n"
            f"Languages (file counts): {languages}\n"
            f"Package managers: {', '.join(package_managers) or 'unknown'}\n"
            f"Structure:\n{tree}"
        )

        engine = get_engine()

        async def on_progress(done: int, total: int) -> None:
            # Reviewing phase spans 20% -> 85% of overall progress.
            progress = 0.20 + 0.65 * (done / max(total, 1))
            await db.update_status(review_id, ReviewStatus.REVIEWING.value, progress,
                                   f"Reviewed {done}/{total} chunks")

        await db.update_status(review_id, ReviewStatus.REVIEWING.value, 0.20,
                               f"Reviewing {len(chunks)} chunks")
        findings, module_notes = await engine.review_chunks(
            chunks, project_context, rules_text, on_progress)

        await db.update_status(review_id, ReviewStatus.REPORTING.value, 0.90, "Generating report")
        report = await engine.generate_report(project_context, findings, module_notes, rules_text)

        result = {
            "review_id": review_id,
            "repository_url": redact_url(repo_url),
            "branch": branch,
            "status": ReviewStatus.COMPLETED.value,
            "created_at": (await db.get_review(review_id) or {}).get("created_at", _now()),
            "completed_at": _now(),
            "project_type": project_type,
            "languages": languages,
            "frameworks": frameworks,
            "files_reviewed": sum(len(c.files) for c in chunks),
            "rules_applied": bool(rules_text),
            "findings": [f.model_dump() for f in findings],
            "report": report.model_dump(),
            "error": None,
        }
        await db.save_result(review_id, ReviewStatus.COMPLETED.value, _now(), result)
        log.info("review %s completed: %d findings", review_id, len(findings))
    except Exception as e:
        log.exception("review %s failed", review_id)
        await db.update_status(review_id, ReviewStatus.FAILED.value, 1.0,
                               "Failed", error=str(e)[:1000])
    finally:
        if workspace is not None:
            repository_service.cleanup(workspace)
