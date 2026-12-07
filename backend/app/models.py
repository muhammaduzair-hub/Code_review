"""Pydantic schemas for the review API."""
from __future__ import annotations

from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field, HttpUrl


class ReviewStatus(str, Enum):
    QUEUED = "queued"
    CLONING = "cloning_repository"
    DETECTING = "detecting_languages"
    ANALYZING = "analyzing_project"
    REVIEWING = "reviewing_files"
    REPORTING = "generating_report"
    COMPLETED = "completed"
    FAILED = "failed"


class RepositoryReviewRequest(BaseModel):
    repository_url: HttpUrl
    branch: Optional[str] = None
    access_token: Optional[str] = Field(
        default=None,
        description="Personal/App access token for private repos. Used only for cloning, never stored.",
    )
    rules_pdf_base64: Optional[str] = Field(
        default=None,
        description="Optional base64-encoded PDF of custom review rules. "
        "When provided, the AI follows these rules while reviewing; "
        "otherwise a generic review is performed.",
    )


class ReviewJobCreated(BaseModel):
    review_id: str
    status: ReviewStatus


class ReviewStatusResponse(BaseModel):
    review_id: str
    status: ReviewStatus
    progress: float = Field(ge=0, le=1)
    detail: str = ""
    error: Optional[str] = None


class Finding(BaseModel):
    file: str
    line: Optional[int] = None
    severity: str  # critical | high | medium | low | info
    category: str  # bug | security | performance | readability | naming | complexity | code_smell | architecture
    title: str
    description: str
    suggestion: Optional[str] = None


class ProjectScores(BaseModel):
    overall: int
    architecture: int
    security: int
    performance: int
    maintainability: int
    test_coverage_estimate: int
    technical_debt_estimate: str


class ReviewReport(BaseModel):
    scores: ProjectScores
    summary: str
    top_critical_issues: list[str]
    top_improvements: list[str]
    high_priority_files: list[str]
    most_complex_files: list[str]
    security_risks: list[str]
    performance_bottlenecks: list[str]
    architecture_violations: list[str]
    code_duplication_summary: str
    estimated_refactoring_effort: str


class ReviewResult(BaseModel):
    review_id: str
    repository_url: str
    branch: Optional[str]
    status: ReviewStatus
    created_at: str
    completed_at: Optional[str] = None
    project_type: Optional[str] = None
    languages: dict[str, int] = {}
    frameworks: list[str] = []
    files_reviewed: int = 0
    rules_applied: bool = False
    findings: list[Finding] = []
    report: Optional[ReviewReport] = None
    error: Optional[str] = None


class ReviewHistoryItem(BaseModel):
    review_id: str
    repository_url: str
    branch: Optional[str]
    status: ReviewStatus
    created_at: str
    completed_at: Optional[str] = None
    overall_score: Optional[int] = None


def redact_url(url: str) -> str:
    """Strip any credential embedded in a URL before persisting/logging."""
    from urllib.parse import urlsplit, urlunsplit

    parts = urlsplit(url)
    if parts.username or parts.password:
        netloc = parts.hostname or ""
        if parts.port:
            netloc += f":{parts.port}"
        parts = parts._replace(netloc=netloc)
    return urlunsplit(parts)


def json_default(o: Any) -> Any:
    """json.dumps hook: serialize Pydantic models via model_dump."""
    if isinstance(o, BaseModel):
        return o.model_dump()
    raise TypeError(f"not serializable: {type(o)}")
