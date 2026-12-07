"""AI review engine: builds prompts, calls the model provider, aggregates results.

Two provider paths, selected by REVIEW_AI_PROVIDER:

- "anthropic" (default): Claude API. Project context is a stable system prompt
  with a cache breakpoint (prompt-cache reads on every chunk after the first),
  and responses use structured outputs (output_config.format json_schema).
- "openai": any OpenAI-compatible endpoint (Google Gemini, Groq, Ollama,
  OpenAI). The JSON schema is embedded in the system prompt and the response
  is parsed tolerantly, since json_schema response_format support varies
  between compatible providers.

Chunks run in parallel behind a semaphore; each chunk retries independently.
Credential errors abort the whole review immediately.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Any, Callable, Coroutine, Optional

import anthropic
import openai

from ..config import (AI_API_KEY, AI_BASE_URL, AI_MODEL, AI_PROVIDER,
                      CHUNK_MAX_RETRIES, PARALLEL_AI_REQUESTS)
from ..models import Finding, ProjectScores, ReviewReport
from .file_scanner import Chunk

log = logging.getLogger(__name__)

_AUTH_ERRORS = (anthropic.AuthenticationError, anthropic.PermissionDeniedError,
                openai.AuthenticationError, openai.PermissionDeniedError)

_FINDINGS_SCHEMA = {
    "type": "object",
    "properties": {
        "findings": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "file": {"type": "string"},
                    "line": {"type": ["integer", "null"]},
                    "severity": {"type": "string",
                                 "enum": ["critical", "high", "medium", "low", "info"]},
                    "category": {"type": "string",
                                 "enum": ["bug", "security", "performance", "readability",
                                          "naming", "complexity", "code_smell", "architecture"]},
                    "title": {"type": "string"},
                    "description": {"type": "string"},
                    "suggestion": {"type": ["string", "null"]},
                },
                "required": ["file", "line", "severity", "category",
                             "title", "description", "suggestion"],
                "additionalProperties": False,
            },
        },
        "module_notes": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Module-level observations: duplicate logic, dependency issues, layer violations",
        },
    },
    "required": ["findings", "module_notes"],
    "additionalProperties": False,
}

_REPORT_SCHEMA = {
    "type": "object",
    "properties": {
        "scores": {
            "type": "object",
            "properties": {
                "overall": {"type": "integer"},
                "architecture": {"type": "integer"},
                "security": {"type": "integer"},
                "performance": {"type": "integer"},
                "maintainability": {"type": "integer"},
                "test_coverage_estimate": {"type": "integer"},
                "technical_debt_estimate": {"type": "string"},
            },
            "required": ["overall", "architecture", "security", "performance",
                         "maintainability", "test_coverage_estimate", "technical_debt_estimate"],
            "additionalProperties": False,
        },
        "summary": {"type": "string"},
        "top_critical_issues": {"type": "array", "items": {"type": "string"}},
        "top_improvements": {"type": "array", "items": {"type": "string"}},
        "high_priority_files": {"type": "array", "items": {"type": "string"}},
        "most_complex_files": {"type": "array", "items": {"type": "string"}},
        "security_risks": {"type": "array", "items": {"type": "string"}},
        "performance_bottlenecks": {"type": "array", "items": {"type": "string"}},
        "architecture_violations": {"type": "array", "items": {"type": "string"}},
        "code_duplication_summary": {"type": "string"},
        "estimated_refactoring_effort": {"type": "string"},
    },
    "required": ["scores", "summary", "top_critical_issues", "top_improvements",
                 "high_priority_files", "most_complex_files", "security_risks",
                 "performance_bottlenecks", "architecture_violations",
                 "code_duplication_summary", "estimated_refactoring_effort"],
    "additionalProperties": False,
}

_REVIEWER_INSTRUCTIONS = (
    "You are an expert code reviewer performing a rigorous audit.\n"
    "Review at file level (bugs, security, performance, readability, naming, "
    "complexity, code smells) and module level (duplicate logic, dependency "
    "issues, architecture, layer violations).\n"
    "Report every genuine issue you find, including ones you are uncertain "
    "about; a downstream step ranks and filters. Do not invent issues in "
    "code you cannot see.\n\n"
)


def _system_text(project_context: str, rules_text: str) -> str:
    """Build the system prompt: reviewer instructions + rules + context."""
    text = _REVIEWER_INSTRUCTIONS
    if rules_text:
        text += (
            "CUSTOM REVIEW RULES (provided by the user — apply these strictly, "
            "in addition to the general review dimensions above; when a custom "
            "rule conflicts with a generic preference, the custom rule wins):\n"
            f"{rules_text}\n\n"
        )
    return text + f"PROJECT CONTEXT:\n{project_context}"


def _extract_json(text: str) -> dict[str, Any]:
    """Parse JSON from a model response, tolerating markdown fences/preambles."""
    text = text.strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    if fenced:
        text = fenced.group(1).strip()
    if not text.startswith("{"):
        start = text.find("{")
        end = text.rfind("}")
        if start == -1 or end <= start:
            raise json.JSONDecodeError("no JSON object in response", text[:100], 0)
        text = text[start:end + 1]
    return json.loads(text)


class AIReviewEngine:
    def __init__(self) -> None:
        self.provider = AI_PROVIDER
        if self.provider == "anthropic":
            self._anthropic = anthropic.AsyncAnthropic()
        else:
            self._openai = openai.AsyncOpenAI(
                base_url=AI_BASE_URL or None,
                api_key=AI_API_KEY or "unset",
            )
        self._semaphore = asyncio.Semaphore(PARALLEL_AI_REQUESTS)

    # -- provider-agnostic JSON completion -------------------------------

    async def _complete_json(self, project_context: str, prompt: str,
                             schema: dict[str, Any], rules_text: str = "") -> dict[str, Any]:
        # One model call returning JSON matching schema, per provider path.
        if self.provider == "anthropic":
            response = await self._anthropic.messages.create(
                model=AI_MODEL,
                max_tokens=16000,
                thinking={"type": "adaptive"},
                system=[{
                    "type": "text",
                    "text": _system_text(project_context, rules_text),
                    "cache_control": {"type": "ephemeral"},
                }],
                messages=[{"role": "user", "content": prompt}],
                output_config={"format": {"type": "json_schema", "schema": schema}},
            )
            text = next(b.text for b in response.content if b.type == "text")
            return json.loads(text)

        # OpenAI-compatible path (Gemini / Groq / Ollama / OpenAI).
        system_text = (
            "Respond with ONLY a single JSON object that validates against this "
            "JSON schema — no prose, no markdown fences:\n"
            + json.dumps(schema)
            + "\n\n"
            + _system_text(project_context, rules_text)
        )
        messages = [
            {"role": "system", "content": system_text},
            {"role": "user", "content": prompt},
        ]
        try:
            response = await self._openai.chat.completions.create(
                model=AI_MODEL,
                messages=messages,
                response_format={"type": "json_object"},
            )
        except openai.BadRequestError:
            # Some compatible endpoints reject response_format; retry without.
            response = await self._openai.chat.completions.create(
                model=AI_MODEL,
                messages=messages,
            )
        content = response.choices[0].message.content or ""
        return _extract_json(content)

    # -- review pipeline --------------------------------------------------

    async def review_chunk(self, chunk: Chunk, project_context: str,
                           rules_text: str = "") -> dict[str, Any]:
        # Concatenate a chunk's files into one prompt and review them.
        blob = "\n\n".join(
            f"===== FILE: {path} =====\n{content}" for path, content in chunk.files
        )
        prompt = (
            "Review the following files. Reference findings by exact relative file "
            "path and line number where possible.\n\n" + blob
        )
        return await self._with_retry(
            lambda: self._complete_json(project_context, prompt, _FINDINGS_SCHEMA, rules_text)
        )

    async def review_chunks(
        self,
        chunks: list[Chunk],
        project_context: str,
        rules_text: str = "",
        on_progress: Optional[Callable[[int, int], Coroutine[Any, Any, None]]] = None,
    ) -> tuple[list[Finding], list[str]]:
        # Review all chunks in parallel; aggregate findings + module notes.
        done = 0
        findings: list[Finding] = []
        module_notes: list[str] = []
        lock = asyncio.Lock()

        async def _one(chunk: Chunk) -> None:
            nonlocal done
            async with self._semaphore:
                try:
                    result = await self.review_chunk(chunk, project_context, rules_text)
                except _AUTH_ERRORS:
                    raise  # bad credentials — fail the whole review immediately
                except Exception:
                    log.exception("chunk review failed after retries; skipping")
                    result = {"findings": [], "module_notes": []}
            async with lock:
                for raw in result.get("findings", []):
                    try:
                        findings.append(Finding(**raw))
                    except Exception:
                        log.warning("dropping malformed finding: %r", raw)
                module_notes.extend(result.get("module_notes", []))
                done += 1
                if on_progress:
                    await on_progress(done, len(chunks))

        await asyncio.gather(*(_one(c) for c in chunks))
        return findings, module_notes

    async def generate_report(
        self,
        project_context: str,
        findings: list[Finding],
        module_notes: list[str],
        rules_text: str = "",
    ) -> ReviewReport:
        # Summarize all findings into one project-wide scored report.
        findings_summary = "\n".join(
            f"- [{f.severity}/{f.category}] {f.file}"
            + (f":{f.line}" if f.line else "")
            + f" — {f.title}: {f.description[:200]}"
            for f in findings[:400]
        ) or "No findings reported."
        notes = "\n".join(f"- {n}" for n in module_notes[:100]) or "None."

        prompt = (
            "Based on the project context and the aggregated per-file findings below, "
            "produce a project-wide review report. Evaluate folder structure, Clean "
            "Architecture compliance, SOLID, DRY, KISS, maintainability, scalability, "
            "security risks, performance bottlenecks, dead code, and technical debt. "
            "Scores are 0-100.\n\n"
            f"MODULE-LEVEL NOTES:\n{notes}\n\n"
            f"FINDINGS:\n{findings_summary}"
        )

        data = await self._with_retry(
            lambda: self._complete_json(project_context, prompt, _REPORT_SCHEMA, rules_text)
        )
        return ReviewReport(scores=ProjectScores(**data.pop("scores")), **data)

    @staticmethod
    async def _with_retry(call: Callable[[], Coroutine[Any, Any, Any]]) -> Any:
        # Retry an AI call with exponential backoff on transient failures.
        # SDKs already retry 429/5xx internally; this covers transient JSON
        # issues and connection drops across the whole call.
        delay = 2.0
        for attempt in range(CHUNK_MAX_RETRIES):
            try:
                return await call()
            except (anthropic.APIConnectionError, anthropic.APIStatusError,
                    openai.APIConnectionError, openai.APIStatusError,
                    json.JSONDecodeError, StopIteration, KeyError) as e:
                # Non-retryable 4xx (bad key, no credit, bad request) — surface now.
                status = getattr(e, "status_code", None)
                if status is not None and status != 429 and status < 500:
                    raise
                if attempt == CHUNK_MAX_RETRIES - 1:
                    raise
                log.warning("AI call failed (%s), retrying in %.0fs", type(e).__name__, delay)
                await asyncio.sleep(delay)
                delay *= 2
