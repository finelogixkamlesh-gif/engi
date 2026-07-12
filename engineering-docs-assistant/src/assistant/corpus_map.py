"""`corpus-map` command: a table of every document and its metadata.

Parses `data/docs/` directly (no index build required) so it can run as
the very first command against a fresh checkout.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from .parser import parse_corpus


def _freshness_age(timestamp: datetime, now: datetime) -> str:
    delta = now - timestamp
    days = delta.days
    if days < 1:
        return "<1 day"
    if days == 1:
        return "1 day"
    return f"{days} days"


def corpus_map_rows(docs_dir: Path, now: datetime | None = None) -> list[dict]:
    now = now or datetime.now(timezone.utc)
    rows = []
    for doc in parse_corpus(docs_dir):
        meta = doc.meta
        rows.append(
            {
                "doc_id": meta.doc_id,
                "title": meta.title,
                "owner": meta.owner,
                "service": meta.service,
                "timestamp": meta.timestamp.isoformat(),
                "freshness_age": _freshness_age(meta.timestamp, now),
                "acl": ", ".join(meta.acl),
                "path": str(meta.path),
            }
        )
    return rows


def render_corpus_map(docs_dir: Path, now: datetime | None = None) -> str:
    rows = corpus_map_rows(docs_dir, now=now)
    columns = ["doc_id", "title", "owner", "service", "timestamp", "freshness_age", "acl", "path"]
    headers = ["Doc ID", "Title", "Owner", "Service", "Timestamp", "Freshness", "ACL Groups", "Path"]

    widths = [len(h) for h in headers]
    for row in rows:
        for i, col in enumerate(columns):
            widths[i] = max(widths[i], len(str(row[col])))

    def fmt_row(values: list[str]) -> str:
        return " | ".join(v.ljust(widths[i]) for i, v in enumerate(values))

    lines = [fmt_row(headers), "-+-".join("-" * w for w in widths)]
    for row in rows:
        lines.append(fmt_row([str(row[col]) for col in columns]))
    return "\n".join(lines)
