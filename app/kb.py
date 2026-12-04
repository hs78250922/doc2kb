"""In-memory BM25 view over the SQLite knowledge base."""

from __future__ import annotations

import threading
from typing import Any

from . import db
from .bm25 import BM25Index
from .text_utils import snippet

_lock = threading.RLock()
_index = BM25Index()


def _rebuild() -> None:
    with _lock:
        _index.build(db.all_chunks())


def rebuild() -> None:
    _rebuild()


def add_document(payload: dict[str, Any], rebuild: bool = True) -> tuple[dict[str, Any], bool]:
    doc, created = db.add_document(payload)
    if created and rebuild:
        _rebuild()
    return doc, created


def delete_document(doc_id: str) -> bool:
    ok = db.delete_document(doc_id)
    if ok:
        rebuild()
    return ok


def search(query: str, k: int = 5) -> list[dict[str, Any]]:
    with _lock:
        hits = _index.search(query, k=k)
    out = []
    for score, record in hits:
        out.append({
            "score": round(score, 4),
            "doc_id": record.get("doc_id"),
            "chunk_id": record.get("chunk_id"),
            "ordinal": record.get("ordinal"),
            "title": record.get("title"),
            "source": record.get("source"),
            "kind": record.get("kind"),
            "tags": record.get("tags"),
            "text": record.get("text"),
            "snippet": snippet(record.get("text") or "", query),
        })
    return out


def stats() -> dict[str, Any]:
    return db.stats()
