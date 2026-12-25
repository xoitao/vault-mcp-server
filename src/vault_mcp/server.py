"""MCP server exposing a personal Markdown knowledge base as Agent tools.

Tools:
  - search_notes(query, limit): keyword + wikilink search over all notes
  - read_note(path): read one note by its vault-relative path
  - list_notes(prefix): list available note paths and titles
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import replace
from pathlib import Path

try:  # mcp 2.x
    from mcp.server.mcpserver import MCPServer as FastMCP
except ImportError:  # mcp 1.x
    from mcp.server.fastmcp import FastMCP

from .config import Config
from .search import build_index, search_notes as do_search
from .source import GitHubSource, LocalSource, NoteSource, SourceError

mcp = FastMCP("vault-mcp")

_config: Config | None = None
_source: NoteSource | None = None
_cache_dir_override: str | None = None
_vault_path_override: str | None = None


def _get_source() -> NoteSource:
    global _source, _config
    if _source is None:
        _config = Config.from_env()
        if _vault_path_override:
            _config = replace(_config, vault_path=_vault_path_override)
        cache_dir = Path(_cache_dir_override).expanduser() if _cache_dir_override else _config.cache_dir
        if _config.mode == "local":
            _source = LocalSource(_config.vault_path, _config.excludes)
        elif _config.mode == "github":
            _source = GitHubSource(
                repo=_config.github_repo,
                token=_config.github_token,
                cache_dir=cache_dir,
                branch=_config.github_branch,
                ttl=_config.sync_ttl,
                excludes=_config.excludes,
            )
        else:
            raise SourceError(
                "No knowledge base configured. Set VAULT_PATH (local folder) or "
                "GITHUB_REPO + GITHUB_TOKEN (GitHub mode). For a quick terminal check, run: "
                'vault-mcp --check --vault-path "C:\\path\\to\\your\\notes". '
                "Note: env vars set inside an Agent client's MCP form only apply to that client, "
                "not to your terminal."
            )
    return _source


def _all_notes() -> list[tuple[str, str]]:
    src = _get_source()
    src.sync()
    return [(rel, src.read_note(rel)) for rel in src.list_notes()]


@mcp.tool()
def search_notes(query: str, limit: int = 10) -> str:
    """Search personal knowledge base notes by keywords (title, tags, wikilinks, body)."""
    try:
        results = do_search(build_index(_all_notes()), query, limit)
        return json.dumps(results, ensure_ascii=False, indent=2)
    except SourceError as exc:
        return f"Error: {exc}"


@mcp.tool()
def read_note(path: str) -> str:
    """Read the full Markdown content of one note, given its vault-relative path."""
    try:
        src = _get_source()
        src.sync()
        return src.read_note(path)
    except SourceError as exc:
        return f"Error: {exc}"


@mcp.tool()
def list_notes(prefix: str = "") -> str:
    """List all note paths in the knowledge base, optionally filtered by path prefix."""
    try:
        src = _get_source()
        src.sync()
        notes = [p for p in src.list_notes() if p.startswith(prefix)]
        return json.dumps({"count": len(notes), "notes": notes}, ensure_ascii=False, indent=2)
    except SourceError as exc:
        return f"Error: {exc}"


def main() -> None:
    global _cache_dir_override, _vault_path_override
    parser = argparse.ArgumentParser(description="Generic Markdown knowledge base MCP server")
    parser.add_argument("--check", action="store_true", help="Verify config and data source, then exit")
    parser.add_argument("--sync", action="store_true", help="Force an incremental GitHub sync, then exit")
    parser.add_argument(
        "--vault-dir",
        dest="vault_dir",
        default=None,
        help="Where to store GitHub knowledge base cache (default: D:/vault-mcp on Windows, ~/vault-mcp otherwise); "
        "each repo gets its own subdirectory named after the repo",
    )
    parser.add_argument(
        "--vault-path",
        dest="vault_path",
        default=None,
        help="Local knowledge base folder (overrides VAULT_PATH, useful with --check)",
    )
    args = parser.parse_args()
    _cache_dir_override = args.vault_dir
    _vault_path_override = args.vault_path

    if args.check or args.sync:
        try:
            src = _get_source()
            if args.sync:
                src.sync(force=True)
            else:
                src.sync()
            notes = src.list_notes()
            info: dict[str, object] = {"mode": _config.mode, "note_count": len(notes)}
            if _config.mode == "local":
                info["vault_path"] = str(src.root())
            elif _config.mode == "github":
                info["cache_dir"] = str(src.root().parent)
            if not notes:
                info["warning"] = "No .md files found in the configured knowledge base"
            print(json.dumps(info, ensure_ascii=False))
        except Exception as exc:  # noqa: BLE001 - CLI diagnostics should be readable, not tracebacks
            print(f"Error: {exc}", file=sys.stderr)
            raise SystemExit(1)
        return

    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
