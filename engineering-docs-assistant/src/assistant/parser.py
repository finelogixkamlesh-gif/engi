"""Markdown parsing: frontmatter metadata + heading-aware sections.

Frontmatter is a minimal ``key: value`` block delimited by ``---`` lines.
We parse it by hand instead of depending on PyYAML so the parser has zero
third-party dependencies.
"""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

from .models import DocMeta, ParsedDoc, Section

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")
_FRONTMATTER_DELIM = "---"


def _parse_timestamp(raw: str) -> datetime:
    raw = raw.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    return datetime.fromisoformat(raw)


def _parse_frontmatter(lines: list[str]) -> tuple[dict, int]:
    """Parse a leading ``---`` delimited key/value block.

    Returns the metadata dict and the line index where the document body
    starts.
    """
    if not lines or lines[0].strip() != _FRONTMATTER_DELIM:
        return {}, 0

    meta: dict = {}
    i = 1
    while i < len(lines) and lines[i].strip() != _FRONTMATTER_DELIM:
        line = lines[i]
        if ":" in line:
            key, value = line.split(":", 1)
            meta[key.strip()] = value.strip()
        i += 1
    body_start = i + 1  # skip the closing '---'
    return meta, body_start


def _parse_sections(lines: list[str]) -> list[Section]:
    sections: list[Section] = []
    stack: list[tuple[int, str]] = []
    buffer: list[str] = []

    def flush():
        text = "\n".join(buffer).strip()
        if text:
            sections.append(
                Section(heading_path=[h for _, h in stack], text=text)
            )
        buffer.clear()

    for line in lines:
        match = _HEADING_RE.match(line)
        if match:
            flush()
            level = len(match.group(1))
            title = match.group(2).strip()
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, title))
        else:
            buffer.append(line)
    flush()
    return sections


def parse_document(path: Path) -> ParsedDoc:
    """Parse a single markdown file into metadata + sections."""
    raw = path.read_text(encoding="utf-8")
    lines = raw.splitlines()
    meta_raw, body_start = _parse_frontmatter(lines)
    body_lines = lines[body_start:]

    acl = [g.strip() for g in meta_raw.get("acl", "").split(",") if g.strip()]
    doc_id = path.stem
    meta = DocMeta(
        doc_id=doc_id,
        title=meta_raw.get("title", doc_id),
        owner=meta_raw.get("owner", "unknown"),
        service=meta_raw.get("service", "unknown"),
        timestamp=_parse_timestamp(meta_raw.get("timestamp", "1970-01-01T00:00:00Z")),
        acl=acl,
        path=path,
    )
    sections = _parse_sections(body_lines)
    return ParsedDoc(meta=meta, sections=sections)


def parse_corpus(docs_dir: Path) -> list[ParsedDoc]:
    """Parse every ``*.md`` file in ``docs_dir``, sorted by filename."""
    return [parse_document(p) for p in sorted(docs_dir.glob("*.md"))]
