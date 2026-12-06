"""Semantic retrieval for the evidence graph (RC22).

Closes the RAG gap found in the 2026-12-06 audit: retrieval was keyword-only.
This module adds a real embedding layer with two backends and graceful
degradation:

* **provider** — an OpenAI-compatible ``/v1/embeddings`` endpoint (the same
  provider configuration the writing stack already uses). Vectors are cached in
  SQLite so each chunk is embedded once.
* **hash** — a deterministic, dependency-free 256-dimension hashed bag-of-words
  vector (the "hashing trick"). It is not semantic, but it is stable, fast, and
  makes hybrid retrieval work with zero configuration; it is the fallback when
  no embedding endpoint is configured.

Retrieval is **hybrid**: cosine similarity over vectors combined with the
existing keyword scorer, then optional reciprocal-rank-fusion rerank. Nothing
here fabricates content: an empty index returns an empty result and says so.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Sequence

EMBED_DIM = 256
_DEFAULT_MODEL = "text-embedding-v4"
_TOKEN_RE = re.compile(r"[\w\u4e00-\u9fff]+", re.UNICODE)
_stop = {
    "the", "a", "an", "and", "or", "of", "to", "in", "on", "for", "with", "is",
    "are", "was", "were", "be", "been", "this", "that", "it", "as", "at", "by",
    "from", "not", "但", "的", "了", "在", "是", "和", "与", "对", "及",
}


def tokenize(text: str) -> list[str]:
    return [token.lower() for token in _TOKEN_RE.findall(text or "") if token.lower() not in _stop and len(token) > 1]


# ---------------------------------------------------------------- backends
def hash_embed(text: str, dim: int = EMBED_DIM) -> list[float]:
    """Deterministic hashed bag-of-words vector. No network, no deps."""
    vector = [0.0] * dim
    tokens = tokenize(text)
    if not tokens:
        return vector
    for token in tokens:
        digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
        index = int.from_bytes(digest[:4], "little") % dim
        sign = 1.0 if digest[4] % 2 == 0 else -1.0
        vector[index] += sign
    norm = math.sqrt(sum(value * value for value in vector)) or 1.0
    return [value / norm for value in vector]


@dataclass(frozen=True)
class ProviderEmbedder:
    """OpenAI-compatible /v1/embeddings client (one batch per call)."""

    base_url: str
    api_key: str
    model: str = _DEFAULT_MODEL
    timeout: float = 30.0
    dim: int = EMBED_DIM
    # injected for tests
    urlopen: Callable[..., Any] | None = None

    def embed_batch(self, texts: Sequence[str]) -> list[list[float]]:
        body = json.dumps({"model": self.model, "input": list(texts)}).encode("utf-8")
        url = self.base_url.rstrip("/") + "/embeddings"
        request = urllib.request.Request(
            url,
            data=body,
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.api_key}"},
            method="POST",
        )
        opener = self.urlopen or urllib.request.urlopen
        with opener(request, timeout=self.timeout) as response:  # noqa: S310 - https enforced by caller config
            payload = json.loads(response.read(8 * 1024 * 1024).decode("utf-8", errors="replace"))
        items = sorted(payload.get("data") or [], key=lambda item: int(item.get("index", 0)))
        vectors = [[float(value) for value in item["embedding"]] for item in items]
        if len(vectors) != len(texts):
            raise EmbeddingError(f"embedding endpoint returned {len(vectors)} vectors for {len(texts)} inputs")
        return [_normalise(vector, self.dim) for vector in vectors]


class EmbeddingError(RuntimeError):
    pass


def _normalise(vector: list[float], dim: int) -> list[float]:
    if len(vector) > dim:
        # provider dims vary; fold deterministically into our fixed width
        folded = [0.0] * dim
        for index, value in enumerate(vector):
            folded[index % dim] += value
        vector = folded
    elif len(vector) < dim:
        vector = list(vector) + [0.0] * (dim - len(vector))
    norm = math.sqrt(sum(value * value for value in vector)) or 1.0
    return [value / norm for value in vector]


def cosine(left: Sequence[float], right: Sequence[float]) -> float:
    if not left or not right or len(left) != len(right):
        return 0.0
    dot = sum(a * b for a, b in zip(left, right))
    na = math.sqrt(sum(a * a for a in left)) or 1.0
    nb = math.sqrt(sum(b * b for b in right)) or 1.0
    return dot / (na * nb)


# ---------------------------------------------------------------- store
class EmbeddingStore:
    """SQLite-backed vector cache: one row per (project, chunk, kind)."""

    def __init__(self, connection_factory: Callable[[], Any]):
        self._conn_factory = connection_factory

    @property
    def conn(self) -> Any:
        return self._conn_factory()

    def ensure_table(self) -> None:
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS chunk_embeddings ("
            " project_id TEXT NOT NULL,"
            " chunk_key TEXT NOT NULL,"
            " kind TEXT NOT NULL,"
            " dim INTEGER NOT NULL,"
            " model TEXT NOT NULL,"
            " vector TEXT NOT NULL,"
            " updated_at TEXT NOT NULL,"
            " PRIMARY KEY (project_id, chunk_key, kind))"
        )
        self.conn.commit()

    def get(self, project_id: str, chunk_key: str, kind: str) -> list[float] | None:
        row = self.conn.execute(
            "SELECT dim, vector FROM chunk_embeddings WHERE project_id=? AND chunk_key=? AND kind=?",
            (project_id, chunk_key, kind),
        ).fetchone()
        if row is None:
            return None
        return [float(value) for value in json.loads(row["vector"])]

    def put(self, project_id: str, chunk_key: str, kind: str, model: str, vector: list[float]) -> None:
        from datetime import datetime, timezone

        self.conn.execute(
            "INSERT INTO chunk_embeddings (project_id, chunk_key, kind, dim, model, vector, updated_at) "
            "VALUES (?,?,?,?,?,?,?) ON CONFLICT(project_id, chunk_key, kind) DO UPDATE SET "
            "model=excluded.model, vector=excluded.vector, updated_at=excluded.updated_at",
            (
                project_id,
                chunk_key,
                kind,
                len(vector),
                model,
                json.dumps(vector),
                datetime.now(timezone.utc).isoformat(timespec="seconds"),
            ),
        )
        self.conn.commit()

    def all_for_project(self, project_id: str, kind: str) -> dict[str, list[float]]:
        rows = self.conn.execute(
            "SELECT chunk_key, vector FROM chunk_embeddings WHERE project_id=? AND kind=?",
            (project_id, kind),
        ).fetchall()
        return {row["chunk_key"]: [float(value) for value in json.loads(row["vector"])] for row in rows}

    def drop_project(self, project_id: str) -> int:
        cursor = self.conn.execute("DELETE FROM chunk_embeddings WHERE project_id=?", (project_id,))
        self.conn.commit()
        return cursor.rowcount


# ---------------------------------------------------------------- retrieval
@dataclass(frozen=True)
class RetrievedChunk:
    chunk_key: str
    text: str
    score: float
    vector_score: float = 0.0
    keyword_score: float = 0.0

    def describe(self) -> dict[str, Any]:
        return {
            "chunkKey": self.chunk_key,
            "score": round(self.score, 4),
            "vectorScore": round(self.vector_score, 4),
            "keywordScore": round(self.keyword_score, 4),
            "text": self.text[:400],
        }


def keyword_score(query_tokens: Iterable[str], text: str) -> float:
    """Overlap ratio of query tokens present in the chunk. Order-free."""
    if not text:
        return 0.0
    haystack = set(tokenize(text))
    if not haystack:
        return 0.0
    tokens = [token for token in query_tokens if token]
    if not tokens:
        return 0.0
    hits = sum(1 for token in tokens if token in haystack)
    return hits / len(tokens)


def rrf_combine(vector_ranked: Sequence[str], keyword_ranked: Sequence[str], k: int = 60) -> dict[str, float]:
    """Reciprocal rank fusion: robust to scale differences between the two lists."""
    scores: dict[str, float] = {}
    for rank, key in enumerate(vector_ranked):
        scores[key] = scores.get(key, 0.0) + 1.0 / (k + rank + 1)
    for rank, key in enumerate(keyword_ranked):
        scores[key] = scores.get(key, 0.0) + 1.0 / (k + rank + 1)
    return scores


@dataclass
class HybridRetriever:
    """Query an embedded chunk index; falls back to pure keyword when empty."""

    store: EmbeddingStore
    embedder: Any | None = None  # ProviderEmbedder or None (hash backend)
    dim: int = EMBED_DIM

    def _backend(self) -> tuple[str, Callable[[str], list[float]]]:
        if self.embedder is not None:
            return f"provider:{self.embedder.model}", lambda text: self.embedder.embed_batch([text])[0]
        return "hash", (lambda text: hash_embed(text, self.dim))

    def index_chunk(self, project_id: str, chunk_key: str, kind: str, text: str) -> dict[str, Any]:
        self.store.ensure_table()
        model, embed = self._backend()
        vector = embed(text)
        self.store.put(project_id, chunk_key, kind, model, vector)
        return {"chunkKey": chunk_key, "model": model, "dim": len(vector)}

    def index_many(
        self, project_id: str, kind: str, chunks: Sequence[tuple[str, str]], *, batch_size: int = 16
    ) -> dict[str, Any]:
        """Embed and store many chunks; batches when a provider is configured."""
        self.store.ensure_table()
        model, _ = self._backend()
        if self.embedder is not None:
            for start in range(0, len(chunks), batch_size):
                batch = chunks[start : start + batch_size]
                vectors = self.embedder.embed_batch([text for _, text in batch])
                for (chunk_key, _), vector in zip(batch, vectors):
                    self.store.put(project_id, chunk_key, kind, model, vector)
        else:
            for chunk_key, text in chunks:
                self.store.put(project_id, chunk_key, kind, model, hash_embed(text, self.dim))
        return {"indexed": len(chunks), "model": model}

    def search(
        self,
        project_id: str,
        kind: str,
        query: str,
        *,
        limit: int = 8,
        texts: dict[str, str] | None = None,
        weights: tuple[float, float] = (0.6, 0.4),
    ) -> dict[str, Any]:
        """Hybrid retrieval: cosine + keyword overlap fused by RRF.

        `texts` maps chunk_key -> chunk text (supplied by the caller because the
        chunk bodies live with the evidence graph, not the vector cache).
        """
        self.store.ensure_table()
        texts = texts or {}
        vectors = self.store.all_for_project(project_id, kind)
        query_tokens = tokenize(query)
        w_vec, w_kw = weights

        keyword_ranked: list[str] = sorted(
            texts,
            key=lambda key: keyword_score(query_tokens, texts[key]),
            reverse=True,
        )
        if not vectors:
            ranked = keyword_ranked[:limit]
            return {
                "backend": "keyword-fallback",
                "query": query[:200],
                "results": [
                    RetrievedChunk(
                        chunk_key=key,
                        text=texts.get(key, ""),
                        score=keyword_score(query_tokens, texts.get(key, "")),
                        keyword_score=keyword_score(query_tokens, texts.get(key, "")),
                    ).describe()
                    for key in ranked
                ],
                "indexedChunks": 0,
            }

        model, embed = self._backend()
        query_vector = embed(query)
        scored: list[tuple[str, float, float, float]] = []
        for chunk_key, vector in vectors.items():
            vscore = cosine(query_vector, vector)
            kscore = keyword_score(query_tokens, texts.get(chunk_key, ""))
            combined = w_vec * vscore + w_kw * kscore
            scored.append((chunk_key, combined, vscore, kscore))
        scored.sort(key=lambda item: item[1], reverse=True)

        vector_ranked = [key for key, _, _, _ in sorted(scored, key=lambda item: item[2], reverse=True)]
        fusion = rrf_combine(vector_ranked, keyword_ranked)
        fused = sorted(scored, key=lambda item: fusion.get(item[0], 0.0), reverse=True)

        results = [
            RetrievedChunk(
                chunk_key=key,
                text=texts.get(key, ""),
                score=combined,
                vector_score=vscore,
                keyword_score=kscore,
            ).describe()
            for key, combined, vscore, kscore in fused[:limit]
        ]
        return {
            "backend": model,
            "query": query[:200],
            "results": results,
            "indexedChunks": len(vectors),
        }


__all__ = [
    "EMBED_DIM",
    "EmbeddingError",
    "EmbeddingStore",
    "HybridRetriever",
    "ProviderEmbedder",
    "RetrievedChunk",
    "cosine",
    "hash_embed",
    "keyword_score",
    "rrf_combine",
    "tokenize",
]
