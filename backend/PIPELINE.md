# Backend Pipeline — Step-by-Step

Deep dive into every stage of a review job. Each section: **what**, **how (code path)**, **why it's done that way**, **edge cases**.

Read alongside these files:

- Orchestrator: [`app/services/job_manager.py`](app/services/job_manager.py) → `_run_review()`
- HTTP layer: [`app/routers/review.py`](app/routers/review.py)
- Services: [`app/services/*.py`](app/services/)
- Persistence: [`app/db.py`](app/db.py)
- Config: [`app/config.py`](app/config.py)

---

## Overview

```
Flutter App
    │  POST /review/repository
    ▼
routers/review.py ──► pdf_rules.extract_rules_text  (if PDF given)
    │
    ▼
job_manager.submit_review
    │  db.insert_review (status=queued)
    │  asyncio.create_task(_run_review)   ← returns HTTP 202 to app now
    │
    ▼
job_manager._run_review           ← the pipeline
    │
    ├── 1. clone_repository       (repository_service)
    ├── 2. detect_languages       (project_analyzer + file_scanner)
    ├── 3. analyze_project        (file_scanner)
    ├── 4. review_chunks          (AIReviewEngine, parallel)
    ├── 5. generate_report        (AIReviewEngine)
    └── 6. save_result + cleanup  (db + repository_service)
```

Progress is written to SQLite at every stage. The app polls `GET /review/status/{id}` (or subscribes to SSE) and reads the values written here.

---

## Stage 0 — Submit and Enqueue

**What:** the app fires the job; the backend returns a ticket instantly and does the work in the background.

**Code path:**

```
router.review.create_repository_review   (routers/review.py:21)
  → pdf_rules.extract_rules_text          (if rules_pdf_base64 present)
  → job_manager.submit_review             (services/job_manager.py:40)
      → uuid.uuid4().hex                  ← the review_id
      → db.insert_review(status="queued")
      → asyncio.create_task(_run_review)  ← background task, not awaited
  ← return HTTP 202 { review_id, status: "queued" }
```

**Why fire-and-forget:**
A full review takes minutes. If the endpoint waited, the HTTP call would hang, mobile clients would time out, and one long request could block the event loop. Instead, submit is O(ms): make an ID, write one row, spawn a task, reply. The app then polls status.

**PDF rules processing** (`pdf_rules.py`):
- base64-decode with `validate=True` (rejects garbage input)
- reject if larger than 10 MB
- `PdfReader` walks pages, `extract_text()` per page
- concatenate, strip. If empty → error (scanned PDFs without OCR aren't supported)
- truncate to 20,000 chars so the AI prompt prefix stays bounded

**Errors:** invalid PDF → HTTP 400. Everything else 202.

**Task lifetime:** the task is held in a module-level `set` so it isn't garbage-collected mid-run:
```python
_tasks: set[asyncio.Task] = set()
_tasks.add(task)
task.add_done_callback(_tasks.discard)
```

---

## Stage 1 — Clone Repository

**What:** download the target repo from Git into a scratch directory.

**Code path:**

```
job_manager._run_review
  → db.update_status(status="cloning_repository", progress=0.05)
  → repository_service.clone_repository(url, branch, token)
      → build authenticated URL (only if token given)
      → asyncio.create_subprocess_exec("git", "clone", ...)
      → wait_for(proc.communicate(), timeout=CLONE_TIMEOUT_SECONDS)
      → shutil.rmtree(dest / ".git")   ← delete git metadata
      → return workspace path
  → del token       ← token dropped from memory
```

**Clone command:**
```bash
git clone --depth 1 --single-branch [--branch <b>] <authenticated_url> <dest>
```

- `--depth 1`: shallow clone, only the latest commit — 10–100× faster on large repos
- `--single-branch`: don't fetch other branches
- `--branch <b>`: only if the user specified one; otherwise the repo's default branch

**Authenticated URL** (`_authenticated_url`):

The token is embedded in the URL for the clone command only. Different Git hosts use different user-part conventions:

| Host      | Username in URL     |
|-----------|--------------------|
| GitHub    | `x-access-token`   |
| Bitbucket | `x-token-auth`     |
| GitLab    | `oauth2`           |
| Others    | `x-access-token`   |

So a GitHub clone becomes:
```
https://x-access-token:<token>@github.com/org/repo.git
```

The token is URL-encoded (`quote(token, safe='')`) so special characters don't break the URL.

**Environment scrubbing:**
```python
env={"GIT_TERMINAL_PROMPT": "0", "PATH": "/usr/bin:/bin:/usr/local/bin"}
```
- `GIT_TERMINAL_PROMPT=0`: git will not prompt for credentials interactively — a bad token fails fast instead of hanging waiting for input.
- Minimal `PATH`: no user-injected shell aliases.

**Why delete `.git/`:**
`git clone` writes the authenticated URL into `.git/config` as the remote. If left there, the token would sit on disk in every workspace. `shutil.rmtree(dest / ".git")` removes the whole directory right after clone. As a bonus, the workspace becomes smaller, and no other code accidentally runs `git` commands against it.

**Timeout:** `CLONE_TIMEOUT_SECONDS = 300`. Beyond that, the subprocess is killed, workspace cleaned up, and `CloneError("Clone timed out")` is raised.

**Error handling:**
- Non-zero exit code → grab stderr, redact the token from it, raise `CloneError` with the first 500 chars.
- Any error → `cleanup(dest)` deletes the partial workspace.

**After clone:** the token is no longer needed. `_run_review` runs `del token` explicitly to remove the reference. This is defence in depth — the token was already consumed by the subprocess and never entered any longer-lived state.

**Destination path:** `WORKSPACE_ROOT / f"repo-{uuid.uuid4().hex}"`. Every job gets its own directory, so parallel jobs don't collide.

---

## Stage 2 — Detect Languages, Frameworks, Project Type

**What:** figure out what kind of project this is so the AI gets the right context.

**Code path:**

```
job_manager._run_review
  → db.update_status(status="detecting_languages", progress=0.12)
  → files = file_scanner.scan_files(workspace)
  → languages = project_analyzer.detect_languages(files, workspace)
  → frameworks = project_analyzer.detect_frameworks(workspace)
  → project_type = project_analyzer.detect_project_type(frameworks, languages)
  → package_managers = project_analyzer.detect_package_manager(workspace)
```

### `scan_files(root)` — file discovery

Iterative walk (explicit stack, no recursion — safer for deep trees):

```python
stack = [root]
while stack:
    current = stack.pop()
    for entry in sorted(current.iterdir()):
        if entry.is_symlink(): continue           # never follow symlinks
        if entry.is_dir() and name not in IGNORED_DIRS
                          and not name.startswith("."):
            stack.append(entry)
        elif entry.is_file():
            found.append(entry)
```

**Ignored directories** (`IGNORED_DIRS`):
```
.git, build, dist, node_modules, Pods, .gradle, .idea, .vscode,
coverage, generated, vendor, __pycache__, .dart_tool, venv, .venv,
target, out, .next, .nuxt, bin, obj, DerivedData, .pytest_cache, .mypy_cache
```
Plus **any directory starting with `.`** is skipped.

**Why:** these are build artefacts and third-party code. Reviewing `node_modules` would burn thousands of AI dollars on code the user didn't write.

**Filtering:** only files with an extension in `SOURCE_EXTS_PRIORITY`:
```
.dart .py .ts .tsx .js .jsx .java .kt .swift .go .rs
.cpp .cc .c .h .cs .php .rb .vue .scala .m .sql .sh
```

**Generated files dropped:** `_is_generated(name)` — filenames containing `.g.dart`, `.freezed.dart`, `.pb.dart`, `.min.js`, `.bundle.js`, `_pb2.py`, `.generated.` are skipped. No point reviewing code the machine wrote.

**Priority order:** files are sorted by their extension's index in `SOURCE_EXTS_PRIORITY`. So `.dart` and `.py` files come first, then TypeScript, then everything else. Reason: `MAX_FILES_PER_REVIEW = 400` caps total files; if the repo has more, we prefer the languages the user probably cares about.

Returns: up to 400 files, in priority order.

### `detect_languages(files, root)` — extension counting

Straight `Counter` on file extensions using the `EXT_LANG` map:
```python
{".py": "Python", ".dart": "Dart", ".ts": "TypeScript", ...}
```
Returns `{Language: file_count, ...}` sorted by count. Example: `{"Dart": 87, "Python": 12}`.

### `detect_frameworks(root)` — marker files

Checks for well-known signal files. It's a tree of `if` statements, roughly:

| Signal                                | Framework     |
|---------------------------------------|---------------|
| `pubspec.yaml` exists                 | Flutter       |
| `android/build.gradle` exists         | Android       |
| `*.xcodeproj` or `Podfile`            | iOS           |
| `package.json` has `react`            | React         |
| `package.json` has `vue`              | Vue           |
| `package.json` has `@angular/core`    | Angular       |
| `package.json` with other deps        | Node          |
| Python markers contain `fastapi`      | FastAPI       |
| Python markers contain `django`       | Django        |
| Python markers contain `flask`        | Flask         |
| `build.gradle` or `pom.xml` has `spring` | Spring Boot |
| `composer.json` contains `laravel`    | Laravel       |
| `go.mod` exists                       | Go            |
| `Cargo.toml` exists                   | Rust          |
| `CMakeLists.txt` exists               | C++/CMake     |
| Any `.csproj` file                    | ASP.NET       |

**Python markers** = concatenation of `requirements.txt`, `pyproject.toml`, `setup.py`, `Pipfile` contents (lowercased). First framework match wins per language.

**Why marker files not code scanning:** fast (~1 file read per framework) and reliable — projects declare their framework in these files by convention.

### `detect_project_type(frameworks, languages)` — the label

Just: first framework if any, else first language, else `"Unknown"`. Used in the AI system prompt so the model knows what it's looking at.

### `detect_package_manager(root)` — build tool

Similar marker-file check:
```
pubspec.yaml → pub
package-lock.json → npm
yarn.lock → yarn
requirements.txt → pip
pyproject.toml → pip/poetry/uv
Cargo.toml → cargo
pom.xml → maven
build.gradle → gradle
...
```

**Why include this in AI context:** the reviewer can point out things like a missing lockfile, mismatched dependency declarations, etc.

---

## Stage 3 — Analyze Project (Build Context and Chunks)

**What:** produce two artefacts the AI review depends on — a **project context string** (shared across every chunk) and a list of **chunks** (each: one AI request).

**Code path:**

```
job_manager._run_review
  → db.update_status(status="analyzing_project", progress=0.18)
  → tree = file_scanner.project_tree(workspace)
  → chunks = file_scanner.build_chunks(files, workspace)
  → project_context = f"Repository: ...\nProject type: ...\nStructure:\n{tree}"
```

### `project_tree(root)` — directory outline

Depth-limited-ish traversal that produces a compact indented listing:
```
lib/
  main.dart
  api_client.dart
  models.dart
android/
  build.gradle.kts
  ...
```

- Skips dot-directories and `IGNORED_DIRS`
- Caps at `max_entries = 300` lines — a huge repo would blow the AI prompt budget otherwise
- Reversed-then-popped stack so the output reads top-down

**Why in the prompt:** the AI can reason about structure — "the app has no test directory", "auth module is duplicated in `services/` and `utils/`" — without any single file needing to describe the whole repo.

### `build_chunks(files, root)` — batch source into AI-sized requests

```python
current = Chunk()
for f in files:
    if f.stat().st_size > MAX_FILE_BYTES: continue   # skip huge (>120KB) files
    if is_binary(f): continue                         # sniff first 4KB for \0
    content = f.read_text(errors="replace")

    if current.size + len(content) > MAX_CHUNK_CHARS:
        chunks.append(current)
        current = Chunk()

    if len(content) > MAX_CHUNK_CHARS:               # single-file oversize
        content = content[:MAX_CHUNK_CHARS] + "\n... [truncated]"

    current.files.append((rel_path, content))
```

**Constants** (from `config.py`):
- `MAX_FILE_BYTES = 120_000` — skip files larger than 120 KB (usually vendored blobs or minified code that slipped past the extension filter)
- `MAX_CHUNK_CHARS = 60_000` — a chunk is ~15k tokens of source

**Binary detection:** read the first 4 KB; if it contains a null byte, treat as binary.

**Packing strategy:** greedy — keep adding files to the current chunk until the next would push it over the budget, then start a new one. Single files that exceed `MAX_CHUNK_CHARS` on their own are truncated.

**Result:** a list of `Chunk` objects, each containing a list of `(relative_path, content)` tuples.

### The `project_context` string

Built in `_run_review` from all the analysis above:
```
Repository: <redacted url>
Project type: Flutter
Frameworks: Flutter, Android, iOS
Languages (file counts): {"Dart": 87, "Kotlin": 4, ...}
Package managers: pub
Structure:
<the tree>
```

This exact string becomes the AI's **system prompt prefix** — the same for every chunk in the review, which is important for the next stage.

---

## Stage 4 — AI Review (Parallel Chunk Reviews)

**What:** send each chunk to the LLM, get back structured findings, aggregate.

**Code path:**

```
job_manager._run_review
  → db.update_status(status="reviewing_files", progress=0.20)
  → engine = AIReviewEngine()
  → findings, module_notes = await engine.review_chunks(
        chunks, project_context, rules_text, on_progress)

engine.review_chunks:
  → for each chunk, spawn a coroutine
  → asyncio.gather(*(_one(c) for c in chunks))
      _one(chunk):
        async with self._semaphore:     ← caps concurrency at PARALLEL_AI_REQUESTS
          result = await review_chunk(chunk, ctx, rules)
        async with lock:
          findings.extend(...)
          module_notes.extend(...)
          done += 1
          await on_progress(done, len(chunks))
```

### The prompt per chunk

Built in `review_chunk`:

```
Review the following files. Reference findings by exact relative file
path and line number where possible.

===== FILE: lib/api_client.dart =====
<file content>

===== FILE: lib/models.dart =====
<file content>
...
```

System prompt = `_system_text(project_context, rules_text)` — reviewer instructions + optional custom rules + project context.

### Structured JSON output

The AI must return JSON matching `_FINDINGS_SCHEMA`:
```json
{
  "findings": [
    {
      "file": "lib/api_client.dart",
      "line": 42,
      "severity": "critical|high|medium|low|info",
      "category": "bug|security|performance|readability|naming|complexity|code_smell|architecture",
      "title": "...",
      "description": "...",
      "suggestion": "..."
    }
  ],
  "module_notes": ["cross-file observation ...", ...]
}
```

Enforced two ways:
- **Anthropic path:** `output_config={"format": {"type": "json_schema", "schema": ...}}` — the model is constrained to emit schema-valid JSON.
- **OpenAI-compatible path:** schema is embedded in the system prompt with strict wording, and `response_format={"type": "json_object"}` requests JSON mode. Some providers (Gemini/Groq via their OpenAI proxy) don't support `response_format`; the code catches `BadRequestError` and retries without it. The response is parsed by `_extract_json`, which tolerates markdown fences and preambles.

### Two provider paths

`AIReviewEngine.__init__` picks based on `AI_PROVIDER`:

- `"anthropic"` → `anthropic.AsyncAnthropic()`
- `"openai"` → `openai.AsyncOpenAI(base_url=..., api_key=...)` — works for OpenAI, Gemini (`generativelanguage.googleapis.com/v1beta/openai/`), Groq, Ollama, anything OpenAI-compatible.

### Prompt caching (Anthropic only)

```python
system=[{
    "type": "text",
    "text": _system_text(project_context, rules_text),
    "cache_control": {"type": "ephemeral"},
}]
```

The system prompt (reviewer instructions + rules + project context + tree) is identical for every chunk in a review. Marking it with an ephemeral cache breakpoint means only the first chunk pays the full input cost; every subsequent chunk reads the cached prefix at ~1/10 the price. On a 20-chunk review this is a big win.

### Adaptive thinking

```python
thinking={"type": "adaptive"}
```

Lets the model spend extra "thinking" tokens on chunks that are harder to review, and skip thinking on trivial ones.

### Concurrency

- `self._semaphore = asyncio.Semaphore(PARALLEL_AI_REQUESTS)` — default 4 for Anthropic/OpenAI, 2 for free-tier providers (Gemini, Groq, Ollama) to respect their rate limits.
- All chunk coroutines are launched with `asyncio.gather`; the semaphore limits how many are actually in-flight at any moment.

### Per-chunk retry

`_with_retry` wraps each call with exponential backoff (2s → 4s → 8s), retrying up to `CHUNK_MAX_RETRIES = 3` times. Retries on:
- `APIConnectionError` (network drop)
- `APIStatusError` with 429 (rate limit) or 5xx
- `JSONDecodeError` (bad response), `KeyError`, `StopIteration` (schema surprises)

**Not retried:** any 4xx that isn't 429. Bad key / no credits / malformed request are surfaced immediately — retrying wouldn't help.

### Auth-error abort

```python
_AUTH_ERRORS = (anthropic.AuthenticationError, anthropic.PermissionDeniedError,
                openai.AuthenticationError, openai.PermissionDeniedError)

except _AUTH_ERRORS:
    raise   # kill the whole review
```

If the API key is bad, don't grind through all chunks silently swallowing the error — fail the whole job immediately with a clear reason.

### Non-auth chunk failures

```python
except Exception:
    log.exception("chunk review failed after retries; skipping")
    result = {"findings": [], "module_notes": []}
```

A single chunk failing after all retries is logged and turns into empty findings. The rest of the review continues. Rationale: better to hand the user a slightly incomplete report than to fail 400 files worth of work because of one bad chunk.

### Progress callback

```python
async def on_progress(done, total):
    progress = 0.20 + 0.65 * (done / max(total, 1))
    await db.update_status(review_id, "reviewing_files", progress,
                           f"Reviewed {done}/{total} chunks")
```

Called from inside the lock (after each chunk lands), so the app's progress bar fills smoothly during this long stage. `0.20 → 0.85` covers all chunks.

### Result aggregation

- Every returned finding is validated against the `Finding` Pydantic model. Malformed ones are logged and dropped, not raised.
- `module_notes` are appended into a flat list.
- Returns: `(findings: list[Finding], module_notes: list[str])`.

---

## Stage 5 — Generate Report

**What:** one final AI call that synthesizes everything into a project-level report — scores, top issues, risks.

**Code path:**

```
job_manager._run_review
  → db.update_status(status="generating_report", progress=0.90)
  → report = engine.generate_report(project_context, findings, module_notes, rules)
      → build compressed findings summary (≤400 findings, first 200 chars of description)
      → _complete_json(context, prompt, _REPORT_SCHEMA)
      → return ReviewReport(scores=..., ...)
```

### The synthesis prompt

The AI does not re-see the source code — that would be too many tokens. Instead it sees:

- Project context (same as before)
- Module-level notes from all chunks (up to 100)
- A one-line-per-finding summary:
  ```
  - [critical/security] lib/api_client.dart:42 — Missing token redaction: <description>
  - [high/performance]  lib/main.dart:120 — N+1 render in list: <description>
  ...
  ```
  (capped at 400 findings to bound the prompt)

The prompt asks it to score the project 0–100 on architecture, security, performance, maintainability, plus a technical-debt estimate, and to produce prioritized lists — `top_critical_issues`, `security_risks`, `most_complex_files`, `architecture_violations`, etc.

### Structured output

Same JSON-schema enforcement as chunk reviews, using `_REPORT_SCHEMA`. Parsed into `ProjectScores` + `ReviewReport` Pydantic models — if the response doesn't validate, `_with_retry` retries and eventually surfaces the failure.

### Why a separate call

The chunk reviews are file-level; they don't see the whole picture. The report stage sees every finding at once and can rank/summarize globally. Splitting it in two also means the expensive chunk reviews aren't repeated if the report prompt needs tweaking.

---

## Stage 6 — Save Result and Clean Up

**What:** persist the completed review and delete the workspace.

**Code path:**

```
job_manager._run_review (final block)
  → result = { review_id, repository_url (redacted), branch, status="completed",
               created_at, completed_at, project_type, languages, frameworks,
               files_reviewed, rules_applied, findings, report, error=None }
  → db.save_result(review_id, "completed", now, result)
      SQL: UPDATE reviews SET status=?, progress=1, completed_at=?, result_json=?
           WHERE review_id=?
  → finally: repository_service.cleanup(workspace)   ← rmtree
```

The whole `result` dict is JSON-encoded and stored in `reviews.result_json`. When the app calls `GET /review/repository/{id}`, the router:

```python
if row["result_json"]:
    return ReviewResult(**json.loads(row["result_json"]))
```

**URL redaction:**
`redact_url()` (in [`models.py`](app/models.py:110)) strips any embedded username/password from the URL before it's stored or logged, using `urlsplit` and rebuilding the netloc from the hostname only. So even if a user submits `https://user:pass@github.com/...`, only `https://github.com/...` ever hits the database.

**Cleanup runs in `finally`:**

```python
finally:
    if workspace is not None:
        repository_service.cleanup(workspace)
```

This means the workspace is removed whether the review succeeded, failed, or errored halfway through. No orphaned clones building up on disk.

**On failure:**
```python
except Exception as e:
    log.exception("review %s failed", review_id)
    await db.update_status(review_id, "failed", 1.0, "Failed", error=str(e)[:1000])
```

The exception is logged in full, but the DB gets only the first 1000 chars of the message — long stack strings don't belong in an API response.

---

## SQLite Schema

Single table (`app/db.py`):

```sql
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
```

- **Live progress** (`status`, `progress`, `detail`) is what the polling endpoint reads.
- **Final result** (`result_json`) is written once at completion — the full `ReviewResult` JSON.
- **`error`** is set on failure and returned in status responses.

`aiosqlite` is used so writes don't block the event loop. All writes go through a single shared connection with `commit()` after every mutation.

---

## Status Values (the state machine)

Defined in [`app/models.py`](app/models.py):

```
queued
  → cloning_repository       progress = 0.05
  → detecting_languages      progress = 0.12
  → analyzing_project        progress = 0.18
  → reviewing_files          progress = 0.20 → 0.85 (fills gradually)
  → generating_report        progress = 0.90
  → completed                progress = 1.00       ← terminal
  → failed                   progress = 1.00       ← terminal (from any stage)
```

The SSE stream (`/review/status/{id}/stream`) tails these values and closes when `status ∈ {completed, failed}`.

---

## Config Knobs (for tuning)

All in [`app/config.py`](app/config.py), overridable via env / `.env`:

| Variable                  | Default    | What it controls                                 |
|---------------------------|------------|--------------------------------------------------|
| `REVIEW_AI_PROVIDER`      | anthropic  | `anthropic` or `openai` (OpenAI-compatible)      |
| `REVIEW_AI_MODEL`         | claude-opus-4-8 | Model name                                 |
| `REVIEW_AI_BASE_URL`      | —          | Endpoint for OpenAI-compatible providers         |
| `REVIEW_AI_API_KEY`       | —          | Key for OpenAI-compatible providers              |
| `ANTHROPIC_API_KEY`       | —          | Key for Anthropic                                |
| `REVIEW_MAX_FILES`        | 400        | Max files per review                             |
| `REVIEW_PARALLEL`         | 4          | Concurrent AI requests                           |
| `MAX_FILE_BYTES`          | 120,000    | Skip files larger than this                      |
| `MAX_CHUNK_CHARS`         | 60,000     | ~15k tokens of source per AI request             |
| `CHUNK_MAX_RETRIES`       | 3          | Per-chunk retry attempts                         |
| `CLONE_TIMEOUT_SECONDS`   | 300        | Hard timeout for `git clone`                     |
| `REVIEW_DB_PATH`          | reviews.db | SQLite file location                             |
| `REVIEW_WORKSPACE`        | /tmp/code-review-workspaces | Where clones live       |

---

## Where to Set a Breakpoint If You Want to Watch This Live

Set breakpoints at every `db.update_status(...)` call in [`_run_review`](app/services/job_manager.py:51). Then submit a review via the app or `curl`:

```bash
curl -X POST http://localhost:8000/review/repository \
  -H 'content-type: application/json' \
  -d '{"repository_url": "https://github.com/some/small-repo"}'
```

The debugger will stop at each stage boundary; step-into to walk the service call.
