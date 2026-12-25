"""Data sources: local folder (direct) or GitHub repository (auto-pull + local cache).

GitHub mode: one Git Trees call lists every .md blob + sha; only changed blobs are
downloaded into a local cache directory. Search always reads the cache, so it is
fast, offline-capable, and does not burn API rate limits.
"""

from __future__ import annotations

import base64
import json
import os
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request

try:  # certifi is optional; when present it avoids Windows system-CA quirks
    import certifi
except ImportError:  # pragma: no cover
    certifi = None
from abc import ABC, abstractmethod
from pathlib import Path


class SourceError(RuntimeError):
    pass


class NoteSource(ABC):
    def __init__(self, excludes: tuple[str, ...] = ()) -> None:
        self.excludes = excludes

    @abstractmethod
    def sync(self, force: bool = False) -> None:
        """Refresh the local readable copy (no-op for local mode)."""

    @abstractmethod
    def root(self) -> Path:
        """Directory that holds the .md files for reading."""

    def is_excluded(self, rel: str) -> bool:
        rel = rel.replace("\\", "/").lstrip("/")
        for ex in self.excludes:
            ex = ex.rstrip("/")
            if rel == ex or rel.startswith(ex + "/"):
                return True
        return False

    def list_notes(self) -> list[str]:
        root = self.root()
        if not root.is_dir():
            hint = ""
            raw = str(root)
            if len(raw) > 2 and raw[1] == ":" and raw[2] not in ("/", "\\"):
                hint = (
                    "  Windows path looks like its backslashes were swallowed "
                    "(e.g. 'C:Users...'); use forward slashes or double backslashes in JSON."
                )
            raise SourceError(f"Note root does not exist: {root}.{hint}")
        result: list[str] = []
        for p in root.rglob("*.md"):
            rel = p.relative_to(root).as_posix()
            if not self.is_excluded(rel):
                result.append(rel)
        return sorted(result)

    def read_note(self, path: str) -> str:
        root = self.root().resolve()
        rel = path.replace("\\", "/").lstrip("/")
        if not rel or ".." in rel.split("/") or self.is_excluded(rel):
            raise SourceError(f"Invalid or excluded note path: {path}")
        target = (root / rel).resolve()
        if not target.is_relative_to(root):
            raise SourceError(f"Path escapes note root: {path}")
        if not target.is_file():
            raise SourceError(f"Note not found: {path}")
        return target.read_text(encoding="utf-8", errors="replace")


class LocalSource(NoteSource):
    def __init__(self, path: str | Path, excludes: tuple[str, ...] = ()) -> None:
        super().__init__(excludes)
        self._root = Path(path).expanduser()

    def sync(self, force: bool = False) -> None:
        return None

    def root(self) -> Path:
        return self._root


class GitHubSource(NoteSource):
    API = "https://api.github.com"

    def __init__(
        self,
        repo: str,
        token: str,
        cache_dir: Path,
        branch: str | None = None,
        ttl: int = 300,
        excludes: tuple[str, ...] = (),
    ) -> None:
        super().__init__(excludes)
        if "/" not in repo:
            raise SourceError("GITHUB_REPO must be in 'owner/repo' format")
        self.owner, self.name = repo.split("/", 1)
        # Token is required for private repos, optional for public ones.
        self.token = token
        self.branch = branch
        self.ttl = ttl
        self._cache_root = Path(cache_dir).expanduser() / self.name
        self._files_dir = self._cache_root / "files"
        self._manifest_path = self._cache_root / "manifest.json"
        self._last_sync = 0.0
        # OpenSSL 3.5 / TLS 1.3 can hit UNEXPECTED_EOF_WHILE_READING behind some
        # networks; cap a preferred transport at TLS 1.2 and keep default ones
        # as fallbacks so GitHub API stays reachable across environments.
        ctx = ssl.create_default_context(cafile=certifi.where()) if certifi else ssl.create_default_context()
        ctx.maximum_version = ssl.TLSVersion.TLSv1_2
        no_proxy = urllib.request.ProxyHandler({})
        self._openers = [
            urllib.request.build_opener(no_proxy, urllib.request.HTTPSHandler(context=ctx)),
            urllib.request.build_opener(no_proxy),
        ]
        proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
        if proxy:
            via_proxy = urllib.request.ProxyHandler({"http": proxy, "https": proxy})
            self._openers.extend(
                [
                    urllib.request.build_opener(via_proxy, urllib.request.HTTPSHandler(context=ctx)),
                    urllib.request.build_opener(via_proxy),
                ]
            )

    def root(self) -> Path:
        return self._files_dir

    def _api(self, path: str) -> dict:
        req = urllib.request.Request(self.API + path, method="GET")
        if self.token:
            req.add_header("Authorization", "Bearer " + self.token)
        req.add_header("Accept", "application/vnd.github+json")
        req.add_header("User-Agent", "vault-mcp-server")
        req.add_header("X-GitHub-Api-Version", "2022-11-28")
        last_err: Exception | None = None
        # Retry once across all transports to absorb transient SSL/proxy hiccups.
        for _ in range(2):
            for opener in self._openers:
                try:
                    with opener.open(req, timeout=60) as resp:
                        return json.loads(resp.read().decode("utf-8", "replace"))
                except urllib.error.HTTPError as exc:
                    # HTTP errors are authoritative (401/403/404), no transport retry.
                    raise SourceError(f"GitHub API error {exc.code} on {path}") from None
                except (urllib.error.URLError, OSError) as exc:
                    last_err = exc
                    continue
        raise SourceError(f"Cannot reach GitHub API: {last_err}")

    def _load_manifest(self) -> dict:
        if self._manifest_path.is_file():
            try:
                return json.loads(self._manifest_path.read_text(encoding="utf-8"))
            except (ValueError, OSError):
                pass
        return {"branch": "", "files": {}}

    def _save_manifest(self, manifest: dict) -> None:
        self._cache_root.mkdir(parents=True, exist_ok=True)
        tmp = self._manifest_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self._manifest_path)

    def sync(self, force: bool = False) -> None:
        now = time.monotonic()
        if not force and self._last_sync and (now - self._last_sync) < self.ttl:
            return
        if not force and self.ttl > 0 and self._last_sync == 0 and self._manifest_path.is_file():
            # Fresh process with a warm cache: trust cache briefly, refresh in background-ish on next call.
            self._last_sync = now
            return

        branch = self.branch
        if not branch:
            info = self._api(f"/repos/{self.owner}/{self.name}")
            branch = info.get("default_branch") or "main"
        tree = self._api(
            f"/repos/{self.owner}/{self.name}/git/trees/{urllib.parse.quote(branch, safe='')}?recursive=1"
        )
        if tree.get("truncated"):
            raise SourceError("GitHub tree was truncated; narrow the repository or use local mode")

        remote: dict[str, str] = {}
        for item in tree.get("tree", []):
            if item.get("type") != "blob":
                continue
            rel = item.get("path", "")
            if not rel.lower().endswith(".md") or self.is_excluded(rel):
                continue
            remote[rel] = item["sha"]

        manifest = self._load_manifest()
        cached: dict[str, str] = manifest.get("files", {})
        changed = [rel for rel, sha in remote.items() if cached.get(rel) != sha]
        stale = [rel for rel in cached if rel not in remote]

        for rel in changed:
            sha = remote[rel]
            blob = self._api(f"/repos/{self.owner}/{self.name}/git/blobs/{sha}")
            content = blob.get("content", "")
            if blob.get("encoding") != "base64":
                raise SourceError(f"Unexpected blob encoding for {rel}")
            data = base64.b64decode(content)
            target = self._files_dir / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)

        for rel in stale:
            target = self._files_dir / rel
            if target.is_file():
                target.unlink()

        self._save_manifest({"branch": branch, "files": remote})
        self._last_sync = now
