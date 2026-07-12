"""Reranking: local cross-encoder if available, else a deterministic
fallback that combines the retrieval score with a freshness bonus.
"""

from __future__ import annotations

from datetime import datetime, timezone

from .models import ScoredChunk

FALLBACK_SCORE_WEIGHT = 0.85
FALLBACK_FRESHNESS_WEIGHT = 0.15
FRESHNESS_HALFLIFE_DAYS = 30.0


def _freshness_bonus(timestamp_iso: str, reference: datetime) -> float:
    ts = datetime.fromisoformat(timestamp_iso)
    age_days = max((reference - ts).total_seconds() / 86400.0, 0.0)
    return 1.0 / (1.0 + age_days / FRESHNESS_HALFLIFE_DAYS)


class Reranker:
    def __init__(self):
        self.backend = "fallback-freshness"
        self._cross_encoder = None
        try:
            from sentence_transformers import CrossEncoder

            self._cross_encoder = CrossEncoder("cross-encoder/ms-marco-MiniLM-L-6-v2")
            self.backend = "cross-encoder/ms-marco-MiniLM-L-6-v2"
        except Exception:
            self._cross_encoder = None

    def rerank(
        self,
        query: str,
        scored_chunks: list[ScoredChunk],
        reference_time: datetime | None = None,
    ) -> list[ScoredChunk]:
        if not scored_chunks:
            return []
        reference_time = reference_time or datetime.now(timezone.utc)

        if self._cross_encoder is not None:
            pairs = [(query, sc.chunk.text) for sc in scored_chunks]
            scores = self._cross_encoder.predict(pairs)
            for sc, score in zip(scored_chunks, scores):
                sc.rerank_score = float(score)
        else:
            for sc in scored_chunks:
                bonus = _freshness_bonus(sc.chunk.timestamp, reference_time)
                sc.rerank_score = (
                    FALLBACK_SCORE_WEIGHT * sc.hybrid_score + FALLBACK_FRESHNESS_WEIGHT * bonus
                )

        return sorted(scored_chunks, key=lambda sc: (-sc.rerank_score, sc.chunk.chunk_id))
