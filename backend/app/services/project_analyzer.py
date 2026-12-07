"""Detect project type, languages, frameworks, package manager, build system."""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

EXT_LANG = {
    ".dart": "Dart", ".py": "Python", ".js": "JavaScript", ".jsx": "JavaScript",
    ".ts": "TypeScript", ".tsx": "TypeScript", ".java": "Java", ".kt": "Kotlin",
    ".swift": "Swift", ".m": "Objective-C", ".go": "Go", ".rs": "Rust",
    ".cpp": "C++", ".cc": "C++", ".cxx": "C++", ".c": "C", ".h": "C/C++ Header",
    ".cs": "C#", ".php": "PHP", ".rb": "Ruby", ".vue": "Vue", ".scala": "Scala",
    ".sh": "Shell", ".sql": "SQL", ".html": "HTML", ".css": "CSS", ".scss": "SCSS",
    ".yaml": "YAML", ".yml": "YAML", ".json": "JSON", ".xml": "XML",
}


def detect_languages(files: list[Path], root: Path) -> dict[str, int]:
    """Count files per language by extension, most common first."""
    counts: Counter[str] = Counter()
    for f in files:
        lang = EXT_LANG.get(f.suffix.lower())
        if lang:
            counts[lang] += 1
    return dict(counts.most_common())


def _package_json_deps(root: Path) -> set[str]:
    """Collect dependency + devDependency names from package.json."""
    pj = root / "package.json"
    if not pj.is_file():
        return set()
    try:
        data = json.loads(pj.read_text(errors="replace"))
    except (json.JSONDecodeError, OSError):
        return set()
    deps: set[str] = set()
    for key in ("dependencies", "devDependencies"):
        deps.update((data.get(key) or {}).keys())
    return deps


def detect_frameworks(root: Path) -> list[str]:
    """Infer frameworks from manifest files and dependency markers."""
    frameworks: list[str] = []

    if (root / "pubspec.yaml").is_file():
        frameworks.append("Flutter")
    if (root / "android").is_dir() and (root / "android" / "build.gradle").exists():
        frameworks.append("Android")
    if any(root.glob("*.xcodeproj")) or (root / "Podfile").is_file():
        frameworks.append("iOS")

    deps = _package_json_deps(root)
    if "react" in deps:
        frameworks.append("React")
    if "vue" in deps:
        frameworks.append("Vue")
    if "@angular/core" in deps:
        frameworks.append("Angular")
    if deps and not {"react", "vue", "@angular/core"} & deps:
        frameworks.append("Node")

    py_markers = ""
    for name in ("requirements.txt", "pyproject.toml", "setup.py", "Pipfile"):
        p = root / name
        if p.is_file():
            try:
                py_markers += p.read_text(errors="replace").lower()
            except OSError:
                pass
    if py_markers:
        if "fastapi" in py_markers:
            frameworks.append("FastAPI")
        elif "django" in py_markers:
            frameworks.append("Django")
        elif "flask" in py_markers:
            frameworks.append("Flask")
        else:
            frameworks.append("Python")

    for gradle in ("build.gradle", "build.gradle.kts", "pom.xml"):
        p = root / gradle
        if p.is_file():
            try:
                if "spring" in p.read_text(errors="replace").lower():
                    frameworks.append("Spring Boot")
                    break
            except OSError:
                pass

    if (root / "composer.json").is_file():
        try:
            if "laravel" in (root / "composer.json").read_text(errors="replace").lower():
                frameworks.append("Laravel")
            else:
                frameworks.append("PHP")
        except OSError:
            pass

    if any(root.glob("*.csproj")) or any(root.glob("**/*.csproj")):
        frameworks.append("ASP.NET")
    if (root / "go.mod").is_file():
        frameworks.append("Go")
    if (root / "Cargo.toml").is_file():
        frameworks.append("Rust")
    if (root / "CMakeLists.txt").is_file():
        frameworks.append("C++/CMake")

    return frameworks


def detect_project_type(frameworks: list[str], languages: dict[str, int]) -> str:
    """Pick a primary type: first framework, else top language."""
    if frameworks:
        return frameworks[0]
    if languages:
        return next(iter(languages))
    return "Unknown"


def detect_package_manager(root: Path) -> list[str]:
    """List package managers present, keyed off their lockfile/manifest."""
    managers = []
    checks = {
        "pubspec.yaml": "pub", "package-lock.json": "npm", "yarn.lock": "yarn",
        "pnpm-lock.yaml": "pnpm", "requirements.txt": "pip", "pyproject.toml": "pip/poetry/uv",
        "Pipfile": "pipenv", "go.mod": "go modules", "Cargo.toml": "cargo",
        "composer.json": "composer", "Gemfile": "bundler", "pom.xml": "maven",
        "build.gradle": "gradle", "build.gradle.kts": "gradle",
    }
    for marker, mgr in checks.items():
        if (root / marker).is_file():
            managers.append(mgr)
    return managers
