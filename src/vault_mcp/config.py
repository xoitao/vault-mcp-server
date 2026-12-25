"""Environment-based configuration. Never logs or persists tokens."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _load_dotenv() -> None:
    """Minimal .env loader (no third-party dependency). Existing env wins."""
    env_path = Path.cwd() / ".env"
    if not env_path.is_file():
        return
    try:
        lines = env_path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def default_cache_dir() -> Path:
    """Large Markdown notes belong on a data drive, not the system C: drive.

    Windows with a D: drive -> D:/vault-mcp; otherwise ~/vault-mcp.
    Each GitHub repo gets its own subdirectory named after the repo.
    """
    if os.name == "nt" and Path("D:/").is_dir():
        return Path("D:/vault-mcp")
    return Path.home() / "vault-mcp"


@dataclass(frozen=True)
class Config:
    vault_path: str | None = None
    github_repo: str | None = None
    github_token: str | None = None
    github_branch: str | None = None
    cache_dir: Path = field(default_factory=default_cache_dir)
    sync_ttl: int = 300
    excludes: tuple[str, ...] = ()

    @property
    def mode(self) -> str:
        if self.vault_path:
            return "local"
        if self.github_repo:
            return "github"
        return "none"

    @classmethod
    def from_env(cls) -> "Config":
        _load_dotenv()
        excludes = tuple(
            p.strip().replace("\\", "/")
            for p in os.environ.get("VAULT_MCP_EXCLUDE", "").split(",")
            if p.strip()
        )
        try:
            ttl = int(os.environ.get("VAULT_MCP_SYNC_TTL", "300"))
        except ValueError:
            ttl = 300
        cache = (
            os.environ.get("VAULT_DIR", "").strip()
            or os.environ.get("VAULT_MCP_CACHE_DIR", "").strip()
        )
        vault_path = os.environ.get("VAULT_PATH", "").strip().strip('"').strip("'").strip() or None
        return cls(
            vault_path=vault_path,
            github_repo=os.environ.get("GITHUB_REPO", "").strip() or None,
            github_token=os.environ.get("GITHUB_TOKEN", "").strip() or None,
            github_branch=os.environ.get("GITHUB_BRANCH", "").strip() or None,
            cache_dir=Path(cache).expanduser() if cache else default_cache_dir(),
            sync_ttl=max(0, ttl),
            excludes=excludes,
        )
