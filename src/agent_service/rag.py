import re

import numpy as np
from rank_bm25 import BM25Okapi


def chunk_text(text: str, max_chars: int = 1200, overlap: int = 200) -> list[str]:
    """Split on blank lines, pack paragraphs into chunks, carry a small overlap."""
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    chunks: list[str] = []
    current = ""
    for p in paragraphs:
        if current and len(current) + len(p) + 2 > max_chars:
            chunks.append(current)
            current = current[-overlap:]          # overlap keeps context across the cut
        current = f"{current}\n\n{p}" if current else p
    if current:
        chunks.append(current)
    return chunks


def tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


class HybridIndex:
    def __init__(self, chunks: list[str], embed):
        self.chunks = chunks
        self.embed = embed                                   # fn: list[str] -> np.ndarray
        self.bm25 = BM25Okapi([tokenize(c) for c in chunks])
        vecs = embed(chunks)
        self.vecs = vecs / np.linalg.norm(vecs, axis=1, keepdims=True)

    def keyword_ranking(self, query: str) -> list[int]:
        scores = self.bm25.get_scores(tokenize(query))
        return list(np.argsort(-scores))

    def vector_ranking(self, query: str) -> list[int]:
        q = self.embed([query])[0]
        q = q / np.linalg.norm(q)
        return list(np.argsort(-(self.vecs @ q)))           # cosine similarity

    def search(self, query: str, k: int = 5, rrf_k: int = 60) -> list[tuple[int, float]]:
        fused: dict[int, float] = {}
        for ranking in (self.keyword_ranking(query), self.vector_ranking(query)):
            for rank, idx in enumerate(ranking[:50]):
                fused[idx] = fused.get(idx, 0.0) + 1.0 / (rrf_k + rank + 1)
        return sorted(fused.items(), key=lambda kv: -kv[1])[:k]