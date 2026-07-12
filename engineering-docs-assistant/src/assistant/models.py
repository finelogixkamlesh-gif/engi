"""Shared data structures for the assistant pipeline."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path


@dataclass
class DocMeta:
    """Metadata extracted from a document's frontmatter."""

    doc_id: str
    title: str
    owner: str
    service: str
    timestamp: datetime
    acl: list[str]
    path: Path


@dataclass
class Section:
    """A heading-delimited section of a parsed document."""

    heading_path: list[str]
    text: str


@dataclass
class ParsedDoc:
    """A document after frontmatter + section parsing."""

    meta: DocMeta
    sections: list[Section]


@dataclass
class Chunk:
    """A retrievable unit of text with full provenance metadata."""

    chunk_id: str
    doc_id: str
    title: str
    heading_path: str
    text: str
    owner: str
    service: str
    timestamp: str
    acl: list[str]

    def to_dict(self) -> dict:
        return {
            "chunk_id": self.chunk_id,
            "doc_id": self.doc_id,
            "title": self.title,
            "heading_path": self.heading_path,
            "text": self.text,
            "owner": self.owner,
            "service": self.service,
            "timestamp": self.timestamp,
            "acl": self.acl,
        }

    @staticmethod
    def from_dict(d: dict) -> "Chunk":
        return Chunk(
            chunk_id=d["chunk_id"],
            doc_id=d["doc_id"],
            title=d["title"],
            heading_path=d["heading_path"],
            text=d["text"],
            owner=d["owner"],
            service=d["service"],
            timestamp=d["timestamp"],
            acl=list(d["acl"]),
        )


@dataclass
class ScoredChunk:
    """A chunk plus the retrieval/rerank scores earned along the pipeline."""

    chunk: Chunk
    vector_score: float = 0.0
    bm25_score: float = 0.0
    hybrid_score: float = 0.0
    rerank_score: float = 0.0

    def as_trace_row(self) -> dict:
        return {
            "chunk_id": self.chunk.chunk_id,
            "doc_id": self.chunk.doc_id,
            "heading_path": self.chunk.heading_path,
            "vector_score": round(self.vector_score, 4),
            "bm25_score": round(self.bm25_score, 4),
            "hybrid_score": round(self.hybrid_score, 4),
            "rerank_score": round(self.rerank_score, 4),
        }


@dataclass
class RetrievalFilters:
    """User-supplied constraints applied before any scoring happens."""

    service: str | None = None
    owner: str | None = None
    groups: list[str] = field(default_factory=list)

    def is_authorized(self, chunk: Chunk) -> bool:
        if not self.groups:
            # No group supplied means no ACL has been granted.
            return False
        return any(g in chunk.acl for g in self.groups)

    def matches(self, chunk: Chunk) -> bool:
        if self.service and chunk.service != self.service:
            return False
        if self.owner and chunk.owner != self.owner:
            return False
        return self.is_authorized(chunk)


@dataclass
class GeneratedAnswer:
    """Final answer produced by the generator, with citations attached."""

    answer: str
    citations: list[str]
    refused: bool
    backend: str
    missing_evidence: str | None = None
