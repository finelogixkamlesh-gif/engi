"""Structure-aware chunking: one chunk per heading section, split further
only when a section's text is long enough to hurt retrieval precision.
"""

from __future__ import annotations

from .models import Chunk, ParsedDoc

MAX_CHUNK_CHARS = 900


def _split_long_text(text: str, max_chars: int) -> list[str]:
    """Split text on paragraph boundaries, packing paragraphs up to
    ``max_chars`` per part without splitting a paragraph mid-sentence."""
    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
    if not paragraphs:
        return [text]

    parts: list[str] = []
    current: list[str] = []
    current_len = 0
    for para in paragraphs:
        if current and current_len + len(para) + 2 > max_chars:
            parts.append("\n\n".join(current))
            current = []
            current_len = 0
        current.append(para)
        current_len += len(para) + 2
    if current:
        parts.append("\n\n".join(current))
    return parts or [text]


def chunk_document(doc: ParsedDoc) -> list[Chunk]:
    """Turn a parsed document's sections into retrievable chunks."""
    chunks: list[Chunk] = []
    meta = doc.meta
    for section_idx, section in enumerate(doc.sections):
        parts = _split_long_text(section.text, MAX_CHUNK_CHARS)
        heading_path = " > ".join(section.heading_path) if section.heading_path else meta.title
        for part_idx, part_text in enumerate(parts):
            suffix = f"-p{part_idx}" if len(parts) > 1 else ""
            chunk_id = f"{meta.doc_id}::s{section_idx}{suffix}"
            chunks.append(
                Chunk(
                    chunk_id=chunk_id,
                    doc_id=meta.doc_id,
                    title=meta.title,
                    heading_path=heading_path,
                    text=part_text,
                    owner=meta.owner,
                    service=meta.service,
                    timestamp=meta.timestamp.isoformat(),
                    acl=list(meta.acl),
                )
            )
    return chunks


def chunk_corpus(docs: list[ParsedDoc]) -> list[Chunk]:
    chunks: list[Chunk] = []
    for doc in docs:
        chunks.extend(chunk_document(doc))
    return chunks
