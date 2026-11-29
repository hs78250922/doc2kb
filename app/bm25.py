"""Small dependency-free BM25 ranker over knowledge chunks."""

from __future__ import annotations

import math
from collections import Counter
from typing import Any, Iterable

from .text_utils import tokenize


class BM25Index:
    def __init__(self, k1: float = 1.5, b: float = 0.75) -> None:
        self.k1 = k1
        self.b = b
        self.docs: list[dict[str, Any]] = []
        self.postings: dict[str, list[tuple[int, int]]] = {}
        self.doc_len: list[int] = []
        self.avgdl = 1.0

    def build(self, records: Iterable[dict[str, Any]]) -> None:
        self.docs = list(records)
        self.postings = {}
        self.doc_len = []
        for idx, record in enumerate(self.docs):
            searchable = f"{record.get('title') or ''} {record.get('text') or ''}"
            tokens = tokenize(searchable)
            self.doc_len.append(len(tokens))
            for term, tf in Counter(tokens).items():
                self.postings.setdefault(term, []).append((idx, tf))
        self.avgdl = (sum(self.doc_len) / len(self.doc_len)) if self.doc_len else 1.0
        self.avgdl = max(1.0, self.avgdl)

    def search(self, query: str, k: int = 5) -> list[tuple[float, dict[str, Any]]]:
        terms = tokenize(query)
        if not terms or not self.docs:
            return []
        scores: dict[int, float] = {}
        n = len(self.docs)
        for term in terms:
            hits = self.postings.get(term) or []
            df = len(hits)
            if not df:
                continue
            idf = math.log(1.0 + (n - df + 0.5) / (df + 0.5))
            for idx, tf in hits:
                dl = self.doc_len[idx]
                denom = tf + self.k1 * (1.0 - self.b + self.b * dl / self.avgdl)
                scores[idx] = scores.get(idx, 0.0) + idf * (tf * (self.k1 + 1.0)) / denom
        ranked = sorted(scores.items(), key=lambda item: (-item[1], item[0]))
        return [(float(score), self.docs[idx]) for idx, score in ranked[: max(1, min(int(k), 50))]]
