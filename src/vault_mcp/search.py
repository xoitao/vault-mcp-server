"""Markdown metadata parsing and keyword + wikilink search (no vector DB)."""

from __future__ import annotations

import re
from dataclasses import dataclass

FRONTMATTER_RE = re.compile(r"\A---\s*\r?\n(.*?)\r?\n---\s*(?:\r?\n|\Z)", re.S)
WIKILINK_RE = re.compile(r"!?\[\[([^\]\|]+?)(?:\\?\|[^\]]*)?\]\]")


@dataclass
class NoteIndex:
    path: str
    title: str
    tags: list[str]
    body: str
    links: list[str]


def parse_frontmatter(text: str) -> tuple[dict[str, object], str]:
    m = FRONTMATTER_RE.match(text)
    if not m:
        return {}, text
    meta: dict[str, object] = {}
    for line in m.group(1).splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        key = key.strip()
        value = value.strip()
        if not key or key.startswith("#"):
            continue
        if value.startswith("[") and value.endswith("]"):
            meta[key] = [v.strip().strip('"').strip("'") for v in value[1:-1].split(",") if v.strip()]
        else:
            meta[key] = value.strip('"').strip("'")
    return meta, text[m.end() :]


def extract_title(text: str, meta: dict[str, object], fallback_path: str) -> str:
    if isinstance(meta.get("title"), str) and meta["title"].strip():
        return meta["title"].strip()
    m = re.search(r"^#\s+(.+)$", text, re.M)
    if m:
        return m.group(1).strip()
    return fallback_path.removesuffix(".md").split("/")[-1]


def extract_tags(meta: dict[str, object]) -> list[str]:
    raw = meta.get("tags", [])
    if isinstance(raw, list):
        return [str(t).lstrip("#") for t in raw]
    if isinstance(raw, str):
        s = raw.strip().strip("[]")
        return [t.strip().lstrip("#") for t in s.split(",") if t.strip()]
    return []


def make_snippet(body: str, terms: list[str], width: int = 90) -> str:
    flat = re.sub(r"\s+", " ", body).strip()
    low = flat.lower()
    pos = min((low.find(t.lower()) for t in terms if low.find(t.lower()) >= 0), default=-1)
    if pos < 0:
        return flat[: width * 2].strip()
    start = max(0, pos - width // 2)
    end = min(len(flat), start + width * 2)
    prefix = "..." if start > 0 else ""
    suffix = "..." if end < len(flat) else ""
    return prefix + flat[start:end].strip() + suffix


def build_index(notes: list[tuple[str, str]]) -> list[NoteIndex]:
    out: list[NoteIndex] = []
    for path, text in notes:
        meta, body = parse_frontmatter(text)
        out.append(
            NoteIndex(
                path=path,
                title=extract_title(body, meta, path),
                tags=extract_tags(meta),
                body=body,
                links=[link.strip().split("/")[-1].removesuffix(".md") for link in WIKILINK_RE.findall(text)],
            )
        )
    return out


def search_notes(index: list[NoteIndex], query: str, limit: int = 10) -> list[dict]:
    terms = [t for t in query.strip().split() if t]
    if not terms:
        return []
    hits: list[tuple[int, dict]] = []
    for note in index:
        title_l = note.title.lower()
        tags_l = " ".join(note.tags).lower()
        links_l = " ".join(note.links).lower()
        body_l = note.body.lower()
        if not all(t.lower() in (title_l + " " + tags_l + " " + links_l + " " + body_l) for t in terms):
            continue
        score = 0
        for t in terms:
            tl = t.lower()
            if tl in title_l:
                score += 6
            if any(tl in tag.lower() for tag in note.tags):
                score += 4
            score += body_l.count(tl)
            if tl in links_l:
                score += 1
        hits.append(
            (
                score,
                {
                    "path": note.path,
                    "title": note.title,
                    "tags": note.tags[:8],
                    "score": score,
                    "snippet": make_snippet(note.body, terms),
                },
            )
        )
    hits.sort(key=lambda pair: (-pair[0], pair[1]["path"]))
    return [item for _, item in hits[: max(1, limit)]]
