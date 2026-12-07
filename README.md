# 🔍 AI Repository Code Review

Paste a Git repository URL and get an AI-powered code review: file-level findings (bugs, security, performance, readability, complexity) plus a project-wide report with scores, top issues, security risks, and technical-debt estimates. Optionally attach a **rules PDF** and the AI reviews against your own standards.

**FastAPI** backend · **Flutter** cross-platform app · works with **Claude, Gemini (free), Groq (free), Ollama (local), or OpenAI**.

---

## ✨ Features

- **Repository-first** — review any public/private GitHub, GitLab, or Bitbucket repo by URL. No file uploads.
- **Custom rules via PDF** — attach a PDF of your review guidelines; the AI follows them strictly. No PDF → generic best-practice review.
- **Multi-level analysis** — file level, module level (duplicate logic, layer violations), and project level (architecture, SOLID, DRY, maintainability, scalability).
- **Rich report** — overall / architecture / security / performance / maintainability scores, test-coverage & tech-debt estimates, top-10 issues & improvements, high-priority and most-complex files, refactoring effort.
- **Live progress** — asynchronous jobs with a real-time status timeline and estimated time remaining.
- **Any AI provider** — one script swaps between Claude, Gemini, Groq, Ollama, or OpenAI.
- **Scales** — chunked, parallel AI processing that never sends the whole repo in one request; handles large repositories.
- **Secure** — access tokens are used only for cloning and never stored; cloned repos are deleted after each review; API keys live in a git-ignored `.env`.

---

## 🏗️ Architecture

```
┌─────────────┐   HTTP/SSE    ┌──────────────────────────────────────────┐
│ Flutter app │ ────────────▶ │ FastAPI backend                          │
│             │               │                                          │
│ • URL form  │               │  POST   /review/repository   submit job  │
│ • Rules PDF │               │  GET    /review/status/{id}  poll        │
│ • Progress  │               │  GET    /review/status/{id}/stream  (SSE)│
│ • Dashboard │               │  GET    /review/repository/{id}  result  │
│ • Issues    │               │  GET    /review/history                  │
└─────────────┘               │  DELETE /review/{id}                     │
                              └────────────────────┬─────────────────────┘
                                                   ▼  background pipeline
   clone (shallow) → detect languages/frameworks → scan & chunk source
   → parallel AI review per chunk → aggregate findings
   → project-wide report → save to SQLite → delete workspace
```

### Backend services (`backend/app/services/`)

| Service | Responsibility |
|---|---|
| `repository_service` | Token auth injection (GitHub/GitLab/Bitbucket), shallow clone, workspace cleanup. Tokens used only for the clone, stripped from stored URLs, logs, and errors. |
| `project_analyzer` | Detects language, framework (Flutter, React, Vue, Angular, Node, FastAPI, Django, Spring, Laravel, ASP.NET, Go, Rust, C++…), package manager, project type. |
| `file_scanner` | Recursive walk; ignores `.git`, `build/`, `node_modules/`, `Pods/`, etc.; skips binary/generated/oversized files; packs sources into token-bounded chunks, core source first. |
| `pdf_rules` | Extracts review rules text from an uploaded PDF (10 MB cap, rejects image-only scans). |
| `ai_review_engine` | Prompt building + optional rules injection, provider-agnostic JSON completion, parallel chunk review behind a semaphore, retries, final report. Claude path uses prompt caching + structured outputs. |
| `job_manager` | Async job lifecycle, status transitions, progress, SQLite persistence, guaranteed workspace cleanup. |

---

## 🚀 Quick Start

### 1. Backend — pick a provider

**Free (recommended): Google Gemini** — get a key (no credit card) at <https://aistudio.google.com/apikey>, then:

```bash
cd backend
./run-backend.sh          # first run creates the venv & installs deps, then exits if unconfigured
./set-gemini-key.sh AIzaSy...YOUR_KEY     # paste your key
./run-backend.sh          # starts on http://localhost:8000
```

That's it — paste key, run. To switch providers later, re-run one script:

```bash
./set-provider.sh gemini     AIzaSy...    # Google Gemini  (free)
./set-provider.sh groq       gsk_...      # Groq           (free)
./set-provider.sh ollama                  # local Ollama   (free, offline)
./set-provider.sh openai     sk-...       # OpenAI         (paid)
./set-provider.sh anthropic  sk-ant-...   # Claude         (paid, best quality)
```

Each script writes a git-ignored `backend/.env`; the backend loads it automatically on start. No shell exports needed.

> **Ollama (fully offline):** `brew install ollama && ollama pull qwen2.5-coder:7b`, then `./set-provider.sh ollama`.

### 2. Flutter app

```bash
cd app
flutter pub get
flutter run --dart-define=API_BASE_URL=http://localhost:8000
```

Choose a device when prompted (Chrome or macOS are easiest — `flutter devices` to list). On a physical phone, replace `localhost` with your computer's LAN IP.

---

## 📱 Using it

1. Open the app, paste a repository URL (optionally a branch).
2. Private repo? Add an access token (GitHub/GitLab/Bitbucket) — kept secure, never stored.
3. Optional: **Attach Review Rules PDF** to review against your own standards.
4. Tap **Review Repository** → watch the live progress timeline.
5. Explore the **Dashboard** (scores, summary, risks) and **Issues** tab (search + severity/category filters).

---

## 🔌 API reference

| Method | Endpoint | Purpose |
|---|---|---|
| `POST` | `/review/repository` | Submit a review → `{review_id, status}` |
| `GET` | `/review/status/{id}` | Poll status + progress |
| `GET` | `/review/status/{id}/stream` | Server-Sent Events live status |
| `GET` | `/review/repository/{id}` | Full result (findings + report) |
| `GET` | `/review/history` | Past reviews |
| `DELETE` | `/review/{id}` | Delete a review |

Submit body:

```json
{
  "repository_url": "https://github.com/user/project",
  "branch": "main",
  "access_token": "optional-token-for-private-repos",
  "rules_pdf_base64": "optional-base64-encoded-rules.pdf"
}
```

```bash
curl -X POST localhost:8000/review/repository \
  -H 'content-type: application/json' \
  -d '{"repository_url": "https://github.com/user/project"}'
```

---

## ⚙️ Configuration

All optional; set in `backend/.env` (the provider scripts manage the AI ones for you).

| Variable | Default | Description |
|---|---|---|
| `REVIEW_AI_PROVIDER` | `anthropic` | `anthropic` or `openai` (Gemini/Groq/Ollama/OpenAI use `openai`) |
| `REVIEW_AI_BASE_URL` | — | OpenAI-compatible endpoint URL |
| `REVIEW_AI_API_KEY` | — | Provider API key (`ANTHROPIC_API_KEY` for Claude) |
| `REVIEW_AI_MODEL` | `claude-opus-4-8` | Model id |
| `REVIEW_PARALLEL` | `4` | Concurrent AI requests (lower for free tiers) |
| `REVIEW_MAX_FILES` | `400` | Cap on files reviewed per repo |
| `REVIEW_DB_PATH` | `reviews.db` | SQLite history file |
| `REVIEW_WORKSPACE` | `/tmp/code-review-workspaces` | Temp clone directory |

---

## 🧰 Tech stack

**Backend:** Python · FastAPI · Uvicorn · `anthropic` + `openai` SDKs · pypdf · aiosqlite · SSE
**App:** Flutter · Material 3 · `http` · `file_picker`

## 🔒 Notes

- Access tokens and API keys are never committed (`.env` is git-ignored) or persisted to the database.
- Free-tier models (Gemini Flash, Llama) produce lighter reviews than Claude Opus — great for testing; use Claude/OpenAI for the deepest analysis.
- Costs (paid providers) scale with repo size; start with small repos and raise `REVIEW_MAX_FILES` as needed.
