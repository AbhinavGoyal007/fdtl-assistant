"""Local embedding and reranking models (fastembed, CPU). Loaded once, on first use."""

from __future__ import annotations

from collections.abc import Sequence
from functools import lru_cache

import numpy as np

from . import config


@lru_cache(maxsize=1)
def _embedder():
    from fastembed import TextEmbedding

    return TextEmbedding(config.EMBED_MODEL, cache_dir=str(config.MODEL_CACHE))


@lru_cache(maxsize=1)
def _reranker():
    from fastembed.rerank.cross_encoder import TextCrossEncoder

    return TextCrossEncoder(config.RERANK_MODEL, cache_dir=str(config.MODEL_CACHE))


def embed_passages(texts: Sequence[str]) -> list[np.ndarray]:
    return list(_embedder().embed(list(texts), batch_size=16))


def embed_query(text: str) -> np.ndarray:
    return next(iter(_embedder().embed([config.EMBED_QUERY_PREFIX + text])))


def rerank_scores(query: str, texts: Sequence[str]) -> list[float]:
    if not texts:
        return []
    return [float(s) for s in _reranker().rerank(query, list(texts), batch_size=16)]
