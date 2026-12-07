"""Application configuration."""
import os
from pathlib import Path

from dotenv import load_dotenv

# Load backend/.env if present, so keys/config persist without shell exports.
load_dotenv(Path(__file__).resolve().parent.parent / ".env")

DB_PATH = Path(os.environ.get("REVIEW_DB_PATH", "reviews.db"))
WORKSPACE_ROOT = Path(os.environ.get("REVIEW_WORKSPACE", "/tmp/code-review-workspaces"))

AI_MODEL = os.environ.get("REVIEW_AI_MODEL", "claude-opus-4-8")

# Provider selection:
#   anthropic (default) — Claude API, needs ANTHROPIC_API_KEY
#   openai              — any OpenAI-compatible endpoint (Gemini, Groq, Ollama,
#                         OpenAI itself) via REVIEW_AI_BASE_URL + REVIEW_AI_API_KEY
AI_PROVIDER = os.environ.get("REVIEW_AI_PROVIDER", "anthropic")
AI_BASE_URL = os.environ.get("REVIEW_AI_BASE_URL", "")
AI_API_KEY = os.environ.get("REVIEW_AI_API_KEY", os.environ.get("OPENAI_API_KEY", ""))

# Chunking / scale limits
MAX_FILE_BYTES = 120_000          # skip files larger than this
MAX_CHUNK_CHARS = 60_000          # ~15k tokens of source per AI request
MAX_FILES_PER_REVIEW = int(os.environ.get("REVIEW_MAX_FILES", "400"))
PARALLEL_AI_REQUESTS = int(os.environ.get("REVIEW_PARALLEL", "4"))
CHUNK_MAX_RETRIES = 3

CLONE_TIMEOUT_SECONDS = 300
