"""SQLite persistence for review jobs and results."""
from __future__ import annotations

import json
from typing import Any, Optional

import aiosqlite

from .config import DB_PATH

_SCHEMA = """
CREATE TABLE IF NOT EXISTS reviews (
    review_id TEXT PRIMARY KEY,
    repository_url TEXT NOT NULL,
    branch TEXT,
    status TEXT NOT NULL,
    progress REAL NOT NULL DEFAULT 0,
    detail TEXT NOT NULL DEFAULT '',
    error TEXT,
    created_at TEXT NOT NULL,
    completed_at TEXT,
    result_json TEXT
);
"""

_db: Optional[aiosqlite.Connection] = None


async def init_db() -> None:
    """Open the SQLite connection and create the reviews table if absent."""
    global _db
    _db = await aiosqlite.connect(DB_PATH)
    _db.row_factory = aiosqlite.Row
    await _db.execute(_SCHEMA)
    await _db.commit()


async def close_db() -> None:
    """Close the shared connection on shutdown."""
    global _db
    if _db:
        await _db.close()
        _db = None


def _conn() -> aiosqlite.Connection:
    """Return the live connection, erroring if init_db has not run."""
    assert _db is not None, "DB not initialized"
    return _db


async def insert_review(review_id: str, repo_url: str, branch: Optional[str],
                        status: str, created_at: str) -> None:
    """Insert a new review row when a job is submitted."""
    await _conn().execute(
        "INSERT INTO reviews (review_id, repository_url, branch, status, created_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (review_id, repo_url, branch, status, created_at),
    )
    await _conn().commit()


async def update_status(review_id: str, status: str, progress: float,
                        detail: str = "", error: Optional[str] = None) -> None:
    """Update job status/progress as the pipeline advances."""
    await _conn().execute(
        "UPDATE reviews SET status = ?, progress = ?, detail = ?, error = ? WHERE review_id = ?",
        (status, progress, detail, error, review_id),
    )
    await _conn().commit()


async def save_result(review_id: str, status: str, completed_at: str,
                      result: dict[str, Any]) -> None:
    """Persist the final review result JSON and mark the job complete."""
    await _conn().execute(
        "UPDATE reviews SET status = ?, progress = 1, completed_at = ?, result_json = ? "
        "WHERE review_id = ?",
        (status, completed_at, json.dumps(result), review_id),
    )
    await _conn().commit()


async def get_review(review_id: str) -> Optional[dict[str, Any]]:
    """Fetch one review row by id, or None if missing."""
    async with _conn().execute(
        "SELECT * FROM reviews WHERE review_id = ?", (review_id,)
    ) as cur:
        row = await cur.fetchone()
    return dict(row) if row else None


async def list_reviews(limit: int = 100) -> list[dict[str, Any]]:
    """Return recent reviews, newest first, for the history endpoint."""
    async with _conn().execute(
        "SELECT review_id, repository_url, branch, status, created_at, completed_at, result_json "
        "FROM reviews ORDER BY created_at DESC LIMIT ?",
        (limit,),
    ) as cur:
        rows = await cur.fetchall()
    return [dict(r) for r in rows]


async def delete_review(review_id: str) -> bool:
    """Delete a review row; return True if a row was removed."""
    cur = await _conn().execute("DELETE FROM reviews WHERE review_id = ?", (review_id,))
    await _conn().commit()
    return cur.rowcount > 0
