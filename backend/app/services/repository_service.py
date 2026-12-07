"""Clone and clean up repositories. Tokens are used only for the clone command
and never written to disk or the database."""
from __future__ import annotations

import asyncio
import shutil
import uuid
from pathlib import Path
from typing import Optional
from urllib.parse import quote, urlsplit, urlunsplit

from ..config import CLONE_TIMEOUT_SECONDS, WORKSPACE_ROOT


class CloneError(Exception):
    pass


def _authenticated_url(url: str, token: Optional[str]) -> str:
    """Embed the access token as basic-auth creds, per-host user scheme."""
    if not token:
        return url
    parts = urlsplit(url)
    host = parts.hostname or ""
    # GitHub/Bitbucket accept x-token-auth style basic auth; GitLab uses oauth2.
    if "gitlab" in host:
        user = "oauth2"
    elif "bitbucket" in host:
        user = "x-token-auth"
    else:
        user = "x-access-token"
    netloc = f"{user}:{quote(token, safe='')}@{host}"
    if parts.port:
        netloc += f":{parts.port}"
    return urlunsplit(parts._replace(netloc=netloc))


async def clone_repository(url: str, branch: Optional[str], token: Optional[str]) -> Path:
    """Shallow-clone into a unique temp workspace and return its path."""
    WORKSPACE_ROOT.mkdir(parents=True, exist_ok=True)
    dest = WORKSPACE_ROOT / f"repo-{uuid.uuid4().hex}"

    cmd = ["git", "clone", "--depth", "1", "--single-branch"]
    if branch:
        cmd += ["--branch", branch]
    cmd += [_authenticated_url(url, token), str(dest)]

    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env={"GIT_TERMINAL_PROMPT": "0", "PATH": "/usr/bin:/bin:/usr/local/bin"},
    )
    try:
        _, stderr = await asyncio.wait_for(proc.communicate(), timeout=CLONE_TIMEOUT_SECONDS)
    except asyncio.TimeoutError:
        proc.kill()
        cleanup(dest)
        raise CloneError("Clone timed out")

    if proc.returncode != 0:
        cleanup(dest)
        msg = stderr.decode(errors="replace")
        if token:
            msg = msg.replace(token, "***")
        raise CloneError(f"git clone failed: {msg.strip()[:500]}")

    # Drop git metadata so the token (in remote config) never lingers on disk.
    shutil.rmtree(dest / ".git", ignore_errors=True)
    return dest


def cleanup(path: Path) -> None:
    """Remove a cloned workspace, ignoring errors."""
    shutil.rmtree(path, ignore_errors=True)
