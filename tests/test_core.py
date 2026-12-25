"""Offline unit tests: no network, no personal data."""

from __future__ import annotations

import base64
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from vault_mcp.config import Config, default_cache_dir
from vault_mcp.search import build_index, parse_frontmatter, search_notes
from vault_mcp.source import GitHubSource, LocalSource, SourceError


def test_frontmatter_and_search():
    a = '---\ntitle: Sleep Log\ntags: [health, sleep]\n---\n# Sleep\nWent to bed at 00:09, deep sleep 180 min.\nSee [[Strength Log]].\n'
    b = '---\ntitle: Strength Log\ntags: [health, training]\n---\n# Strength\nSquat 50kg, row 45kg.\n'
    idx = build_index([("health/sleep.md", a), ("health/strength.md", b)])
    assert parse_frontmatter(a)[0]["title"] == "Sleep Log"
    hits = search_notes(idx, "sleep")
    assert hits[0]["path"] == "health/sleep.md"
    assert hits[0]["score"] >= 6
    assert search_notes(idx, "squat 50kg")[0]["path"] == "health/strength.md"
    assert search_notes(idx, "") == []


def test_local_source_and_excludes(tmp_path: Path):
    (tmp_path / "a.md").write_text("# A\nhello world\n", encoding="utf-8")
    secret = tmp_path / "private"
    secret.mkdir()
    (secret / "keys.md").write_text("TOP SECRET", encoding="utf-8")
    src = LocalSource(tmp_path, excludes=("private/",))
    assert src.list_notes() == ["a.md"]
    assert src.read_note("a.md").startswith("# A")
    try:
        src.read_note("../outside.md")
        raise AssertionError("expected traversal error")
    except SourceError:
        pass
    try:
        src.read_note("private/keys.md")
        raise AssertionError("expected exclude error")
    except SourceError:
        pass


def test_github_incremental_sync(tmp_path: Path, monkeypatch):
    files = {"README.md": "# Home\n", "notes/a.md": "# A\nfoo\n"}
    shas = {p: "sha-" + str(i + 1) for i, p in enumerate(files)}
    calls: list[str] = []

    src = GitHubSource("demo/notes", "fake-token", tmp_path, branch="main", ttl=0)
    assert src.root().parent == tmp_path / "notes"  # cache dir uses repo name

    def fake_api(path: str):
        calls.append(path)
        if "/git/trees/" in path:
            return {"truncated": False, "tree": [{"type": "blob", "path": p, "sha": s} for p, s in shas.items()]}
        if "/git/blobs/" in path:
            sha = path.rsplit("/", 1)[-1]
            name = next(p for p, s in shas.items() if s == sha)
            return {"encoding": "base64", "content": base64.b64encode(files[name].encode()).decode()}
        raise AssertionError(path)

    monkeypatch.setattr(src, "_api", fake_api)
    src.sync(force=True)
    assert src.list_notes() == ["README.md", "notes/a.md"]
    assert src.read_note("notes/a.md") == "# A\nfoo\n"
    first_calls = len(calls)

    # Second sync: no changes -> tree only, no blob downloads.
    src.sync(force=True)
    assert len(calls) - first_calls == 1

    # Third sync: one file changed -> only that blob downloaded, stale file removed.
    del files["README.md"]
    del shas["README.md"]
    files["notes/a.md"] = "# A\nbar\n"
    shas["notes/a.md"] = "sha-new"
    src.sync(force=True)
    assert src.list_notes() == ["notes/a.md"]
    assert src.read_note("notes/a.md") == "# A\nbar\n"


def test_local_config_and_check(tmp_path: Path, monkeypatch, capsys):
    (tmp_path / "note.md").write_text("# Note\n", encoding="utf-8")
    monkeypatch.setenv("VAULT_PATH", f'"{tmp_path}"')
    monkeypatch.delenv("GITHUB_REPO", raising=False)
    assert Config.from_env().vault_path == str(tmp_path)

    from vault_mcp import server

    monkeypatch.setattr(server, "_source", None)
    monkeypatch.setattr(server, "_config", None)
    monkeypatch.setattr(server, "_vault_path_override", None)
    monkeypatch.setattr(server, "_cache_dir_override", None)
    monkeypatch.setattr(sys, "argv", ["vault-mcp", "--check"])
    server.main()
    out = capsys.readouterr().out.strip()
    assert '"mode": "local"' in out and '"note_count": 1' in out

    # Explicit --vault-path override also works with --check
    monkeypatch.delenv("VAULT_PATH", raising=False)
    monkeypatch.setattr(server, "_source", None)
    monkeypatch.setattr(sys, "argv", ["vault-mcp", "--check", "--vault-path", str(tmp_path)])
    server.main()
    assert '"note_count": 1' in capsys.readouterr().out.strip()


def test_swallowed_backslash_hint(tmp_path: Path):
    src = LocalSource("C:Usersdemo/notes")
    try:
        src.list_notes()
        raise AssertionError("expected SourceError")
    except SourceError as exc:
        assert "backslashes were swallowed" in str(exc)


def test_public_repo_without_token(tmp_path: Path, monkeypatch):
    src = GitHubSource("demo/public", "", tmp_path, ttl=0)
    seen: list[str] = []

    def fake_api(path: str):
        seen.append(path)
        return {"truncated": False, "tree": []}

    monkeypatch.setattr(src, "_api", fake_api)
    src.sync(force=True)
    assert seen == ["/repos/demo/public", "/repos/demo/public/git/trees/main?recursive=1"]


def test_cache_dir_config(monkeypatch):
    assert default_cache_dir().name == "vault-mcp"
    monkeypatch.setenv("VAULT_DIR", str(Path("D:/custom-vault")))
    monkeypatch.delenv("VAULT_MCP_CACHE_DIR", raising=False)
    assert Config.from_env().cache_dir == Path("D:/custom-vault")
    monkeypatch.setenv("VAULT_MCP_CACHE_DIR", str(Path("D:/legacy-vault")))
    assert Config.from_env().cache_dir == Path("D:/custom-vault")  # VAULT_DIR wins


if __name__ == "__main__":
    import pytest

    raise SystemExit(pytest.main([__file__, "-q"]))
