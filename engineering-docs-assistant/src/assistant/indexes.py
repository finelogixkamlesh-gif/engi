"""Local index building and storage.

Everything here degrades gracefully through three tiers so the assistant
works with zero third-party packages installed, and gets progressively
better if `sentence-transformers` / `scikit-learn` / `faiss` / `rank_bm25`
happen to be available:

  embeddings:    sentence-transformers  ->  sklearn TF-IDF  ->  hashing bag-of-words
  vector search: faiss                  ->  sklearn NearestNeighbors -> brute-force cosine
  keyword search: rank_bm25             ->  pure-python BM25

The `index` command precomputes chunks + embeddings + BM25 tokens once and
persists them under `.local_index/`. Retrieval always filters chunks by
ACL/owner/service *before* any vector or keyword search touches them, so
unauthorized chunks are never scored.
"""

from __future__ import annotations

import hashlib
import json
import math
import pickle
import re
from pathlib import Path

from .chunker import chunk_corpus
from .models import Chunk, DocMeta, ParsedDoc
from .parser import parse_corpus

TOKEN_RE = re.compile(r"[a-z0-9]+")
HASH_DIM = 256


def tokenize(text: str) -> list[str]:
    return TOKEN_RE.findall(text.lower())


def _normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(x * x for x in vec))
    if norm == 0:
        return vec
    return [x / norm for x in vec]


def _dot(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


def _stable_hash(token: str, dim: int) -> int:
    digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
    return int(digest, 16) % dim


def _hash_bow(text: str, dim: int) -> list[float]:
    vec = [0.0] * dim
    for tok in tokenize(text):
        vec[_stable_hash(tok, dim)] += 1.0
    return vec


class EmbeddingBackend:
    """Tiered embedding backend: sentence-transformers > sklearn TF-IDF > hashing."""

    def __init__(self):
        self.kind = "hashing"
        self.model_id: str | None = None
        self.dim = HASH_DIM
        self._st_model = None
        self._tfidf = None

    @property
    def name(self) -> str:
        if self.kind == "st":
            return f"sentence-transformers/{self.model_id}"
        if self.kind == "tfidf":
            return "sklearn-tfidf"
        return "hashing-bag-of-words"

    @classmethod
    def create(cls, fit_texts: list[str], model_id: str = "all-MiniLM-L6-v2") -> "EmbeddingBackend":
        backend = cls()
        try:
            from sentence_transformers import SentenceTransformer

            backend._st_model = SentenceTransformer(model_id)
            backend.kind = "st"
            backend.model_id = model_id
            return backend
        except Exception:
            pass

        try:
            from sklearn.feature_extraction.text import TfidfVectorizer

            vectorizer = TfidfVectorizer()
            vectorizer.fit(fit_texts)
            backend._tfidf = vectorizer
            backend.kind = "tfidf"
            return backend
        except Exception:
            pass

        backend.kind = "hashing"
        return backend

    def encode(self, texts: list[str]) -> list[list[float]]:
        if self._st_model is not None:
            vecs = self._st_model.encode(list(texts), normalize_embeddings=True)
            return [[float(x) for x in v] for v in vecs]
        if self._tfidf is not None:
            matrix = self._tfidf.transform(texts)
            out = []
            for row in matrix:
                dense = row.toarray()[0]
                out.append(_normalize([float(x) for x in dense]))
            return out
        return [_normalize(_hash_bow(t, self.dim)) for t in texts]

    def save(self, index_dir: Path) -> None:
        info = {"kind": self.kind, "model_id": self.model_id, "dim": self.dim}
        (index_dir / "embedding_backend.json").write_text(json.dumps(info, indent=2))
        if self._tfidf is not None:
            with open(index_dir / "tfidf_vectorizer.pkl", "wb") as f:
                pickle.dump(self._tfidf, f)

    @classmethod
    def load(cls, index_dir: Path) -> "EmbeddingBackend":
        info = json.loads((index_dir / "embedding_backend.json").read_text())
        backend = cls()
        backend.kind = info["kind"]
        backend.model_id = info.get("model_id")
        backend.dim = info.get("dim", HASH_DIM)
        if backend.kind == "st":
            from sentence_transformers import SentenceTransformer

            backend._st_model = SentenceTransformer(backend.model_id)
        elif backend.kind == "tfidf":
            with open(index_dir / "tfidf_vectorizer.pkl", "rb") as f:
                backend._tfidf = pickle.load(f)
        return backend


class BM25Fallback:
    """Pure-python BM25 (Okapi) used when `rank_bm25` is not installed."""

    K1 = 1.5
    B = 0.75

    def __init__(self, corpus_tokens: list[list[str]]):
        self.corpus_tokens = corpus_tokens
        self.doc_len = [len(doc) for doc in corpus_tokens]
        self.avg_len = sum(self.doc_len) / len(self.doc_len) if corpus_tokens else 0.0
        self.df: dict[str, int] = {}
        for doc in corpus_tokens:
            for term in set(doc):
                self.df[term] = self.df.get(term, 0) + 1
        self.n_docs = len(corpus_tokens)

    def _idf(self, term: str) -> float:
        df = self.df.get(term, 0)
        return math.log(1 + (self.n_docs - df + 0.5) / (df + 0.5))

    def get_scores(self, query_tokens: list[str]) -> list[float]:
        scores = []
        for doc, dlen in zip(self.corpus_tokens, self.doc_len):
            counts: dict[str, int] = {}
            for term in doc:
                counts[term] = counts.get(term, 0) + 1
            score = 0.0
            for term in query_tokens:
                if term not in counts:
                    continue
                freq = counts[term]
                idf = self._idf(term)
                denom = freq + self.K1 * (1 - self.B + self.B * dlen / (self.avg_len or 1))
                score += idf * (freq * (self.K1 + 1)) / (denom or 1)
            scores.append(score)
        return scores


def bm25_search(query: str, candidate_tokens: dict[str, list[str]]) -> dict[str, float]:
    """Score candidate chunks (already ACL-filtered) with BM25."""
    if not candidate_tokens:
        return {}
    chunk_ids = list(candidate_tokens.keys())
    corpus = [candidate_tokens[cid] for cid in chunk_ids]
    query_tokens = tokenize(query)

    try:
        from rank_bm25 import BM25Okapi

        bm25 = BM25Okapi(corpus)
    except Exception:
        bm25 = BM25Fallback(corpus)

    scores = bm25.get_scores(query_tokens)
    return dict(zip(chunk_ids, [float(s) for s in scores]))


def vector_search(query_vec: list[float], candidate_vecs: dict[str, list[float]]) -> dict[str, float]:
    """Cosine-similarity search over an already ACL-filtered candidate set."""
    if not candidate_vecs:
        return {}
    chunk_ids = list(candidate_vecs.keys())
    vectors = [candidate_vecs[cid] for cid in chunk_ids]

    try:
        import numpy as np

        mat = np.array(vectors, dtype="float32")
        q = np.array(query_vec, dtype="float32")
        try:
            import faiss

            dim = mat.shape[1]
            index = faiss.IndexFlatIP(dim)
            index.add(mat)
            sims, idxs = index.search(q.reshape(1, -1), len(chunk_ids))
            scores = {chunk_ids[i]: float(s) for s, i in zip(sims[0], idxs[0]) if i != -1}
            return scores
        except Exception:
            pass
        try:
            from sklearn.neighbors import NearestNeighbors

            n_neighbors = min(len(chunk_ids), len(chunk_ids))
            nn = NearestNeighbors(metric="cosine", n_neighbors=n_neighbors)
            nn.fit(mat)
            dists, idxs = nn.kneighbors(q.reshape(1, -1))
            scores = {chunk_ids[i]: float(1 - d) for d, i in zip(dists[0], idxs[0])}
            return scores
        except Exception:
            pass
        sims = mat @ q
        return {chunk_ids[i]: float(sims[i]) for i in range(len(chunk_ids))}
    except Exception:
        return {cid: _dot(vec, query_vec) for cid, vec in candidate_vecs.items()}


# ---------------------------------------------------------------------------
# Persisted index build/load
# ---------------------------------------------------------------------------


def build_index(docs_dir: Path, index_dir: Path) -> dict:
    """Parse the corpus, chunk it, embed it, and persist everything."""
    index_dir.mkdir(parents=True, exist_ok=True)

    docs: list[ParsedDoc] = parse_corpus(docs_dir)
    chunks: list[Chunk] = chunk_corpus(docs)

    with open(index_dir / "chunks.jsonl", "w", encoding="utf-8") as f:
        for chunk in chunks:
            f.write(json.dumps(chunk.to_dict()) + "\n")

    doc_meta = [
        {
            "doc_id": d.meta.doc_id,
            "title": d.meta.title,
            "owner": d.meta.owner,
            "service": d.meta.service,
            "timestamp": d.meta.timestamp.isoformat(),
            "acl": d.meta.acl,
            "path": str(d.meta.path),
        }
        for d in docs
    ]
    (index_dir / "doc_meta.json").write_text(json.dumps(doc_meta, indent=2))

    texts = [c.text for c in chunks]
    backend = EmbeddingBackend.create(texts)
    vectors = backend.encode(texts)
    embeddings = {c.chunk_id: v for c, v in zip(chunks, vectors)}
    (index_dir / "embeddings.json").write_text(json.dumps(embeddings))
    backend.save(index_dir)

    bm25_tokens = {c.chunk_id: tokenize(c.text) for c in chunks}
    (index_dir / "bm25_tokens.json").write_text(json.dumps(bm25_tokens))

    build_info = {
        "num_docs": len(docs),
        "num_chunks": len(chunks),
        "embedding_backend": backend.name,
    }
    (index_dir / "build_info.json").write_text(json.dumps(build_info, indent=2))
    return build_info


class IndexStore:
    """Read-only view over a persisted `.local_index/` directory."""

    def __init__(self, index_dir: Path):
        self.index_dir = index_dir
        if not (index_dir / "chunks.jsonl").exists():
            raise FileNotFoundError(
                f"No index found at {index_dir}. Run `python -m assistant.cli index` first."
            )

        self.chunks: dict[str, Chunk] = {}
        with open(index_dir / "chunks.jsonl", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                chunk = Chunk.from_dict(json.loads(line))
                self.chunks[chunk.chunk_id] = chunk

        self.doc_meta: list[dict] = json.loads((index_dir / "doc_meta.json").read_text())
        self.embeddings: dict[str, list[float]] = json.loads(
            (index_dir / "embeddings.json").read_text()
        )
        self.bm25_tokens: dict[str, list[str]] = json.loads(
            (index_dir / "bm25_tokens.json").read_text()
        )
        self.build_info: dict = json.loads((index_dir / "build_info.json").read_text())
        self._embedding_backend: EmbeddingBackend | None = None

    @property
    def embedding_backend(self) -> EmbeddingBackend:
        if self._embedding_backend is None:
            self._embedding_backend = EmbeddingBackend.load(self.index_dir)
        return self._embedding_backend

    def all_chunks(self) -> list[Chunk]:
        return list(self.chunks.values())
