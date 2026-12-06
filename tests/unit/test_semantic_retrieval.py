"""RC22: semantic retrieval (vector RAG) unit tests.

No network: the provider backend is exercised through an injected urlopen stub;
the default backend is the deterministic hash embedder.
"""

from __future__ import annotations

import io
import json

import pytest

from runtime.thesis.semantic_retrieval import (
    EMBED_DIM,
    EmbeddingStore,
    HybridRetriever,
    ProviderEmbedder,
    cosine,
    hash_embed,
    keyword_score,
    rrf_combine,
)


class MemoryConn:
    """Tiny stand-in for the sqlite connection the store expects.

    Uses a real in-memory sqlite database via the store's SQL, since the store
    issues real SQL text; a dict-based fake drifts too easily.
    """

    def __init__(self):
        import sqlite3

        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row

    def execute(self, sql, params=()):
        return self.conn.execute(sql, params)

    def commit(self):
        self.conn.commit()


class _Result:
    def __init__(self, rowcount):
        self.rowcount = rowcount
        self._rows: list = []

    @property
    def fetchall(self):
        rows = self._rows
        return lambda: rows

    @property
    def fetchone(self):
        return lambda: None

    @property
    def scalar(self):
        return lambda: None


class _Row:
    def __init__(self, values):
        if values is None:
            self.dim = self.vector = None
        else:
            self.vector = values[0]


@pytest.fixture()
def store():
    conn_wrapper = MemoryConn()
    return EmbeddingStore(lambda: conn_wrapper.conn)


def test_hash_embed_is_deterministic_and_normalised():
    a = hash_embed("transformer attention mechanism")
    b = hash_embed("transformer attention mechanism")
    assert a == b
    assert len(a) == EMBED_DIM
    assert abs(sum(x * x for x in a) - 1.0) < 1e-6
    assert hash_embed("完全不同的文本") != a


def test_cosine_similarity_direction():
    same = cosine(hash_embed("cat sat"), hash_embed("cat sat"))
    assert same > 0.999
    assert cosine(hash_embed("quantum computing"), hash_embed("cat sat")) < 0.5


def test_keyword_score_overlap_ratio():
    tokens = ["transformer", "attention"]
    assert keyword_score(tokens, "the transformer uses attention") == 1.0
    assert keyword_score(tokens, "transformer only") == 0.5
    assert keyword_score(tokens, "") == 0.0


def test_rrf_fusion_prefers_hits_in_both_lists():
    fusion = rrf_combine(["a", "b", "c"], ["b", "d"])
    assert fusion["b"] > fusion["a"]  # b appears in both


def test_index_and_hybrid_search(store):
    retriever = HybridRetriever(store)  # hash backend
    texts = {
        "c1": "Attention is all you need: the transformer architecture",
        "c2": "Random walk sampling on graphs",
        "c3": "BERT pre-training of deep bidirectional transformers",
    }
    summary = retriever.index_many("prj_test", "evidence", list(texts.items()))
    assert summary["indexed"] == 3 and summary["model"] == "hash"

    result = retriever.search("prj_test", "evidence", "transformer attention", texts=texts, limit=2)
    assert result["backend"] == "hash"
    assert len(result["results"]) == 2
    assert result["results"][0]["chunkKey"] in {"c1", "c3"}  # both transformer hits beat c2
    assert result["results"][0]["text"].startswith(("Attention", "BERT"))


def test_search_falls_back_to_keyword_when_index_empty(store):
    retriever = HybridRetriever(store)
    result = retriever.search("prj_empty", "evidence", "anything", texts={"x": "anything here"})
    assert result["backend"] == "keyword-fallback"
    assert result["results"][0]["chunkKey"] == "x"
    assert result["indexedChunks"] == 0


def _fake_urlopen(payload):
    class _Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def _open(request, timeout=None):
        return _Resp(json.dumps(payload).encode("utf-8"))

    return _open


def test_provider_embedder_parses_batch_and_normalises():
    payload = {
        "data": [
            {"index": 1, "embedding": [1.0, 0.0]},
            {"index": 0, "embedding": [0.0, 2.0]},
        ]
    }
    embedder = ProviderEmbedder(base_url="https://api.example.com", api_key="k", dim=2, urlopen=_fake_urlopen(payload))
    vectors = embedder.embed_batch(["a", "b"])
    assert vectors[0] == [0.0, 1.0]  # index 1 mapped back to input 1, normalised
    assert vectors[1] == [1.0, 0.0]


def test_provider_embedder_rejects_count_mismatch():
    payload = {"data": [{"index": 0, "embedding": [1.0]}]}
    embedder = ProviderEmbedder(base_url="https://api.example.com", api_key="k", dim=1, urlopen=_fake_urlopen(payload))
    with pytest.raises(Exception, match="returned 1 vectors for 2"):
        embedder.embed_batch(["a", "b"])
