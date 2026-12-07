"""Walk the repo, skip junk, chunk source files for AI review."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from ..config import MAX_CHUNK_CHARS, MAX_FILE_BYTES, MAX_FILES_PER_REVIEW

IGNORED_DIRS = {
    ".git", "build", "dist", "node_modules", "Pods", ".gradle", ".idea",
    ".vscode", "coverage", "generated", "vendor", "__pycache__", ".dart_tool",
    "venv", ".venv", "target", "out", ".next", ".nuxt", "bin", "obj",
    "DerivedData", ".pytest_cache", ".mypy_cache",
}

# Reviewable source extensions, in priority order (core source first).
SOURCE_EXTS_PRIORITY = [
    ".dart", ".py", ".ts", ".tsx", ".js", ".jsx", ".java", ".kt", ".swift",
    ".go", ".rs", ".cpp", ".cc", ".c", ".h", ".cs", ".php", ".rb", ".vue",
    ".scala", ".m", ".sql", ".sh",
]
CONFIG_EXTS = [".yaml", ".yml", ".json", ".gradle", ".toml"]

_GENERATED_MARKERS = (".g.dart", ".freezed.dart", ".pb.dart", ".min.js",
                      ".bundle.js", "_pb2.py", ".generated.")


@dataclass
class Chunk:
    """A batch of files small enough for one AI request."""
    files: list[tuple[str, str]] = field(default_factory=list)  # (relative_path, content)

    @property
    def size(self) -> int:
        return sum(len(c) for _, c in self.files)


def _is_generated(name: str) -> bool:
    """True for machine-generated files (codegen, minified) we skip."""
    return any(m in name for m in _GENERATED_MARKERS)


def _is_binary(path: Path) -> bool:
    """Treat a file as binary if a NUL byte appears in the first 4KB."""
    try:
        with open(path, "rb") as f:
            return b"\0" in f.read(4096)
    except OSError:
        return True


def scan_files(root: Path) -> list[Path]:
    """All candidate files under root, ignored dirs pruned, priority ordered."""
    found: list[Path] = []
    stack = [root]
    while stack:
        current = stack.pop()
        try:
            entries = sorted(current.iterdir())
        except OSError:
            continue
        for entry in entries:
            if entry.is_symlink():
                continue
            if entry.is_dir():
                if entry.name not in IGNORED_DIRS and not entry.name.startswith("."):
                    stack.append(entry)
            elif entry.is_file():
                found.append(entry)

    rank = {ext: i for i, ext in enumerate(SOURCE_EXTS_PRIORITY)}
    source = [f for f in found
              if f.suffix.lower() in rank and not _is_generated(f.name)]
    source.sort(key=lambda f: (rank[f.suffix.lower()], str(f)))
    return source[:MAX_FILES_PER_REVIEW]


def build_chunks(files: list[Path], root: Path) -> list[Chunk]:
    """Pack files into chunks bounded by MAX_CHUNK_CHARS."""
    chunks: list[Chunk] = []
    current = Chunk()
    for f in files:
        try:
            if f.stat().st_size > MAX_FILE_BYTES or _is_binary(f):
                continue
            content = f.read_text(errors="replace")
        except OSError:
            continue
        rel = str(f.relative_to(root))
        entry_size = len(content)
        if current.files and current.size + entry_size > MAX_CHUNK_CHARS:
            chunks.append(current)
            current = Chunk()
        # Oversized single file: truncate to chunk budget.
        if entry_size > MAX_CHUNK_CHARS:
            content = content[:MAX_CHUNK_CHARS] + "\n... [truncated]"
        current.files.append((rel, content))
    if current.files:
        chunks.append(current)
    return chunks


def project_tree(root: Path, max_entries: int = 300) -> str:
    """Compact directory outline used as shared project context."""
    lines: list[str] = []
    stack: list[tuple[Path, int]] = [(root, 0)]
    while stack and len(lines) < max_entries:
        current, depth = stack.pop()
        try:
            entries = sorted(current.iterdir(), key=lambda e: (e.is_file(), e.name))
        except OSError:
            continue
        for entry in reversed(entries):
            if entry.name.startswith(".") or entry.name in IGNORED_DIRS:
                continue
            if entry.is_dir():
                stack.append((entry, depth + 1))
            lines.append("  " * depth + entry.name + ("/" if entry.is_dir() else ""))
    return "\n".join(lines[:max_entries])
