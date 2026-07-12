"""Grounded answer generation.

Uses a local Ollama model (llama3.1 / mistral) if reachable, otherwise
falls back to an extractive generator that only ever emits sentences
copied from retrieved, authorized chunks. Either way:

  - Every factual sentence is cited with [doc_id:chunk_id].
  - If no authorized chunk was retrieved, or none of the retrieved
    chunks share any key terms with the question, the assistant refuses
    and states what evidence is missing instead of guessing.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request

from .indexes import tokenize
from .models import GeneratedAnswer, ScoredChunk

OLLAMA_TAGS_URL = "http://localhost:11434/api/tags"
OLLAMA_GENERATE_URL = "http://localhost:11434/api/generate"
OLLAMA_CANDIDATE_MODELS = ["llama3.1", "mistral"]
OLLAMA_CONNECT_TIMEOUT = 1.5
OLLAMA_GENERATE_TIMEOUT = 60

STOPWORDS = {
    "the", "a", "an", "is", "are", "do", "does", "did", "how", "what", "why",
    "when", "where", "who", "in", "on", "of", "to", "for", "and", "or", "we",
    "our", "it", "this", "that", "be", "with", "by", "was", "were", "can",
    "will", "would", "should", "did", "have", "has", "had", "not", "any",
}


def _keyword_terms(text: str) -> set[str]:
    return {t for t in tokenize(text) if len(t) >= 3 and t not in STOPWORDS}


GENERIC_DF_RATIO = 0.6  # a term shared by more than this fraction of the retrieved
                        # pool (e.g. the product name repeated in every chunk) carries
                        # ~no discriminating signal and shouldn't count as "grounding".
MIN_SALIENT_OVERLAP = 2


def _has_lexical_grounding(query: str, chunks: list[ScoredChunk], top_n: int = 3) -> bool:
    """Require the question's *distinctive* terms -- not just any shared word --
    to actually appear in the top retrieved chunks. A single incidental match
    (e.g. a shared year in a timestamp, or the product name every chunk repeats)
    is not enough evidence that the retrieved content answers the question."""
    query_terms = _keyword_terms(query)
    if not query_terms:
        return True

    pool = chunks or []
    total = len(pool) or 1
    df: dict[str, int] = {}
    for sc in pool:
        for term in _keyword_terms(sc.chunk.text) | _keyword_terms(sc.chunk.heading_path):
            df[term] = df.get(term, 0) + 1

    salient_terms = {t for t in query_terms if df.get(t, 0) / total <= GENERIC_DF_RATIO}
    if not salient_terms:
        # every query term is common across the whole retrieved pool (e.g. a
        # single-word query); fall back to plain overlap rather than over-refusing.
        salient_terms = query_terms

    top_terms: set[str] = set()
    for sc in chunks[:top_n]:
        top_terms |= _keyword_terms(sc.chunk.text) | _keyword_terms(sc.chunk.heading_path)

    required = min(MIN_SALIENT_OVERLAP, len(salient_terms))
    return len(salient_terms & top_terms) >= required


def _ollama_model() -> str | None:
    """Return the first available candidate model name, or None if Ollama
    is not running / not installed."""
    try:
        with urllib.request.urlopen(OLLAMA_TAGS_URL, timeout=OLLAMA_CONNECT_TIMEOUT) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None
    available = {m.get("name", "").split(":")[0] for m in data.get("models", [])}
    for candidate in OLLAMA_CANDIDATE_MODELS:
        if candidate in available:
            return candidate
    return None


def _format_context(chunks: list[ScoredChunk]) -> str:
    return "\n\n".join(f"[{sc.chunk.doc_id}:{sc.chunk.chunk_id}] {sc.chunk.text}" for sc in chunks)


def _call_ollama(model: str, query: str, chunks: list[ScoredChunk]) -> str | None:
    prompt = (
        "You are an engineering-docs assistant. Answer the question using ONLY the "
        "context below. Cite every factual claim inline with its bracketed tag, "
        "e.g. [doc_id:chunk_id]. If the context does not contain the answer, say so "
        "explicitly instead of guessing.\n\n"
        f"Context:\n{_format_context(chunks)}\n\nQuestion: {query}\nAnswer:"
    )
    payload = json.dumps({"model": model, "prompt": prompt, "stream": False}).encode("utf-8")
    req = urllib.request.Request(
        OLLAMA_GENERATE_URL,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=OLLAMA_GENERATE_TIMEOUT) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return (data.get("response") or "").strip() or None
    except Exception:
        return None


def _extractive_answer(query: str, chunks: list[ScoredChunk], max_sentences: int = 4) -> str:
    """Pick the most query-relevant sentences from retrieved chunks only."""
    query_terms = _keyword_terms(query)
    candidates = []
    for sc in chunks:
        normalized_text = " ".join(sc.chunk.text.split())
        for sentence in re.split(r"(?<=[.!?])\s+", normalized_text):
            sentence = sentence.strip()
            if not sentence:
                continue
            overlap = len(_keyword_terms(sentence) & query_terms)
            candidates.append((overlap, sc.rerank_score, sentence, sc))

    candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)
    chosen = [c for c in candidates if c[0] > 0][:max_sentences]
    if not chosen:
        chosen = candidates[:1]

    return " ".join(f"{sentence} [{sc.chunk.doc_id}:{sc.chunk.chunk_id}]" for _, _, sentence, sc in chosen)


def _refusal(reason: str) -> GeneratedAnswer:
    return GeneratedAnswer(
        answer="I don't have enough authorized evidence to answer this question.",
        citations=[],
        refused=True,
        backend="none",
        missing_evidence=reason,
    )


def generate(query: str, reranked: list[ScoredChunk]) -> GeneratedAnswer:
    """Produce a grounded, cited answer from already-authorized, reranked chunks."""
    if not reranked:
        return _refusal(
            "No authorized chunks matched the requested filters. Either the "
            "service/owner filters exclude every relevant document, or the "
            "caller's ACL group does not grant access to any document that "
            "could answer this question."
        )

    if not _has_lexical_grounding(query, reranked):
        top_ids = ", ".join(f"{sc.chunk.doc_id}:{sc.chunk.chunk_id}" for sc in reranked[:3])
        return _refusal(
            "Retrieved chunks do not share any key terms with the question "
            f"(closest candidates were {top_ids}); the authorized corpus does "
            "not appear to contain evidence for this question."
        )

    model = _ollama_model()
    if model:
        answer = _call_ollama(model, query, reranked)
        if answer:
            citations = [f"{sc.chunk.doc_id}:{sc.chunk.chunk_id}" for sc in reranked]
            return GeneratedAnswer(
                answer=answer, citations=citations, refused=False, backend=f"ollama:{model}"
            )

    answer = _extractive_answer(query, reranked)
    citations = [
        f"{sc.chunk.doc_id}:{sc.chunk.chunk_id}"
        for sc in reranked
        if f"[{sc.chunk.doc_id}:{sc.chunk.chunk_id}]" in answer
    ]
    if not citations:
        citations = [f"{reranked[0].chunk.doc_id}:{reranked[0].chunk.chunk_id}"]
    return GeneratedAnswer(answer=answer, citations=citations, refused=False, backend="extractive")
