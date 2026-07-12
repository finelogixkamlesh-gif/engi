"""Retrieval: ACL/owner/service filtering, then vector / keyword / hybrid search.

Filtering always happens before scoring. `bm25_search` and `vector_search`
in `indexes.py` only ever see the already-authorized candidate set, so an
unauthorized chunk is never compared against a query, let alone returned.
"""

from __future__ import annotations

from .indexes import IndexStore, bm25_search, tokenize, vector_search
from .models import Chunk, RetrievalFilters, ScoredChunk

HYBRID_VECTOR_WEIGHT = 0.5
HYBRID_BM25_WEIGHT = 0.5

VALID_MODES = ("vector", "keyword", "hybrid")


def _min_max_normalize(scores: dict[str, float]) -> dict[str, float]:
    if not scores:
        return {}
    values = list(scores.values())
    lo, hi = min(values), max(values)
    if hi - lo < 1e-12:
        return {k: (1.0 if hi > 0 else 0.0) for k in scores}
    return {k: (v - lo) / (hi - lo) for k, v in scores.items()}


class Retriever:
    def __init__(self, store: IndexStore):
        self.store = store

    def authorized_chunks(self, filters: RetrievalFilters) -> list[Chunk]:
        """Every chunk the caller is allowed to see, before any scoring."""
        return [c for c in self.store.all_chunks() if filters.matches(c)]

    def retrieve(
        self,
        query: str,
        filters: RetrievalFilters,
        mode: str = "hybrid",
        top_k: int = 5,
    ) -> list[ScoredChunk]:
        if mode not in VALID_MODES:
            raise ValueError(f"Unknown retrieval mode: {mode!r}. Expected one of {VALID_MODES}.")

        candidates = self.authorized_chunks(filters)
        if not candidates:
            return []

        candidate_ids = [c.chunk_id for c in candidates]
        vector_scores: dict[str, float] = {}
        bm25_scores: dict[str, float] = {}

        if mode in ("vector", "hybrid"):
            candidate_vecs = {cid: self.store.embeddings[cid] for cid in candidate_ids}
            query_vec = self.store.embedding_backend.encode([query])[0]
            vector_scores = vector_search(query_vec, candidate_vecs)

        if mode in ("keyword", "hybrid"):
            candidate_tokens = {cid: self.store.bm25_tokens[cid] for cid in candidate_ids}
            bm25_scores = bm25_search(query, candidate_tokens)

        norm_vector = _min_max_normalize(vector_scores) if vector_scores else {}
        norm_bm25 = _min_max_normalize(bm25_scores) if bm25_scores else {}

        results: list[ScoredChunk] = []
        for cid in candidate_ids:
            v = vector_scores.get(cid, 0.0)
            b = bm25_scores.get(cid, 0.0)
            nv = norm_vector.get(cid, 0.0)
            nb = norm_bm25.get(cid, 0.0)
            if mode == "vector":
                hybrid = nv
            elif mode == "keyword":
                hybrid = nb
            else:
                hybrid = HYBRID_VECTOR_WEIGHT * nv + HYBRID_BM25_WEIGHT * nb
            results.append(
                ScoredChunk(
                    chunk=self.store.chunks[cid],
                    vector_score=v,
                    bm25_score=b,
                    hybrid_score=hybrid,
                )
            )

        results.sort(key=lambda r: r.hybrid_score, reverse=True)
        return results[:top_k]
