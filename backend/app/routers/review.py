"""Review API routes."""
from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, HTTPException
from sse_starlette.sse import EventSourceResponse

from .. import db
from ..models import (RepositoryReviewRequest, ReviewHistoryItem, ReviewJobCreated,
                      ReviewResult, ReviewStatus, ReviewStatusResponse)
from ..services import job_manager
from ..services.pdf_rules import RulesPdfError, extract_rules_text

router = APIRouter(prefix="/review", tags=["review"])

_TERMINAL = {ReviewStatus.COMPLETED.value, ReviewStatus.FAILED.value}


@router.post("/repository", response_model=ReviewJobCreated, status_code=202)
async def create_repository_review(body: RepositoryReviewRequest) -> ReviewJobCreated:
    """Queue a repo review job, extracting optional PDF rules first."""
    rules_text = ""
    if body.rules_pdf_base64:
        try:
            rules_text = extract_rules_text(body.rules_pdf_base64)
        except RulesPdfError as e:
            raise HTTPException(400, str(e))
    review_id = await job_manager.submit_review(
        str(body.repository_url), body.branch, body.access_token, rules_text
    )
    return ReviewJobCreated(review_id=review_id, status=ReviewStatus.QUEUED)


@router.get("/repository/{review_id}", response_model=ReviewResult)
async def get_repository_review(review_id: str) -> ReviewResult:
    """Return the full result if done, else a minimal in-progress view."""
    row = await db.get_review(review_id)
    if not row:
        raise HTTPException(404, "Review not found")
    if row["result_json"]:
        return ReviewResult(**json.loads(row["result_json"]))
    return ReviewResult(
        review_id=row["review_id"],
        repository_url=row["repository_url"],
        branch=row["branch"],
        status=ReviewStatus(row["status"]),
        created_at=row["created_at"],
        error=row["error"],
    )


@router.get("/history", response_model=list[ReviewHistoryItem])
async def get_history() -> list[ReviewHistoryItem]:
    """List past reviews with their overall score pulled from the report."""
    rows = await db.list_reviews()
    items = []
    for row in rows:
        score = None
        if row["result_json"]:
            report = json.loads(row["result_json"]).get("report")
            if report:
                score = report["scores"]["overall"]
        items.append(ReviewHistoryItem(
            review_id=row["review_id"],
            repository_url=row["repository_url"],
            branch=row["branch"],
            status=ReviewStatus(row["status"]),
            created_at=row["created_at"],
            completed_at=row["completed_at"],
            overall_score=score,
        ))
    return items


@router.get("/status/{review_id}", response_model=ReviewStatusResponse)
async def get_status(review_id: str) -> ReviewStatusResponse:
    """Single-shot status/progress poll for a job."""
    row = await db.get_review(review_id)
    if not row:
        raise HTTPException(404, "Review not found")
    return ReviewStatusResponse(
        review_id=review_id,
        status=ReviewStatus(row["status"]),
        progress=row["progress"],
        detail=row["detail"],
        error=row["error"],
    )


@router.get("/status/{review_id}/stream")
async def stream_status(review_id: str) -> EventSourceResponse:
    """SSE stream of status updates until the review reaches a terminal state."""
    if not await db.get_review(review_id):
        raise HTTPException(404, "Review not found")

    async def generator():
        last: tuple | None = None
        while True:
            row = await db.get_review(review_id)
            if row is None:
                break
            snapshot = (row["status"], row["progress"], row["detail"])
            if snapshot != last:
                last = snapshot
                yield {
                    "event": "status",
                    "data": json.dumps({
                        "review_id": review_id,
                        "status": row["status"],
                        "progress": row["progress"],
                        "detail": row["detail"],
                        "error": row["error"],
                    }),
                }
            if row["status"] in _TERMINAL:
                break
            await asyncio.sleep(1)

    return EventSourceResponse(generator())


@router.delete("/{review_id}", status_code=204)
async def delete_review(review_id: str) -> None:
    """Delete a review record; 404 if it does not exist."""
    if not await db.delete_review(review_id):
        raise HTTPException(404, "Review not found")
