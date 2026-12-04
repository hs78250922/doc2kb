"""SQLite storage for documents and retrieval chunks."""

from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator

from . import config, text_utils

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    id          TEXT PRIMARY KEY,
    title       TEXT NOT NULL,
    source      TEXT NOT NULL UNIQUE,
    kind        TEXT,
    mode        TEXT,
    text        TEXT NOT NULL,
    tags        TEXT,
    meta_json   TEXT,
    char_count  INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS chunks (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    doc_id   TEXT NOT NULL,
    ordinal  INTEGER NOT NULL,
    text     TEXT NOT NULL,
    UNIQUE(doc_id, ordinal),
    FOREIGN KEY(doc_id) REFERENCES documents(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_chunks_doc ON chunks(doc_id);
"""


@contextmanager
def _connect() -> Iterator[sqlite3.Connection]:
    config.ensure_dirs()
    conn = sqlite3.connect(config.DB_PATH, timeout=30)
    try:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.executescript(SCHEMA)
        with conn:
            yield conn
    finally:
        conn.close()


def _doc(row: sqlite3.Row, chunk_count: int | None = None) -> dict[str, Any]:
    out = dict(row)
    try:
        out["meta"] = json.loads(out.pop("meta_json") or "{}")
    except (ValueError, TypeError):
        out["meta"] = {}
    out["chunks"] = chunk_count if chunk_count is not None else 0
    return out


def init_db() -> None:
    with _connect():
        pass


def get_by_source(source: str) -> dict[str, Any] | None:
    with _connect() as conn:
        row = conn.execute("SELECT * FROM documents WHERE source=?", (source,)).fetchone()
        if row is None:
            return None
        count = conn.execute("SELECT COUNT(*) FROM chunks WHERE doc_id=?", (row["id"],)).fetchone()[0]
        return _doc(row, int(count))


def get_document(doc_id: str) -> dict[str, Any] | None:
    with _connect() as conn:
        row = conn.execute("SELECT * FROM documents WHERE id=?", (doc_id,)).fetchone()
        if row is None:
            return None
        count = conn.execute("SELECT COUNT(*) FROM chunks WHERE doc_id=?", (doc_id,)).fetchone()[0]
        return _doc(row, int(count))


def list_documents(limit: int = 200) -> list[dict[str, Any]]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT d.*, (SELECT COUNT(*) FROM chunks c WHERE c.doc_id=d.id) AS chunk_count "
            "FROM documents d ORDER BY d.created_at DESC LIMIT ?",
            (max(1, min(int(limit), 1000)),),
        ).fetchall()
        out = []
        for row in rows:
            item = _doc(row)
            item["chunks"] = int(row["chunk_count"])
            out.append(item)
        return out


def add_document(payload: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    """Insert a document and its chunks. Returns (document, created_new)."""
    text = payload.get("text") or ""
    if not str(text).strip():
        raise ValueError("document text is empty")
    source = str(payload.get("source") or "").strip()
    if not source:
        raise ValueError("document source is required")
    doc_id = str(payload.get("id") or uuid.uuid4().hex)
    created_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with _connect() as conn:
        cur = conn.execute(
            "INSERT OR IGNORE INTO documents "
            "(id, title, source, kind, mode, text, tags, meta_json, char_count, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                doc_id,
                payload.get("title") or "document",
                source,
                payload.get("kind"),
                payload.get("mode"),
                text,
                payload.get("tags") or "",
                json.dumps(payload.get("meta") or {}, ensure_ascii=False),
                len(text),
                created_at,
            ),
        )
        created = cur.rowcount == 1
        if not created:
            row = conn.execute(
                "SELECT * FROM documents WHERE source=? OR id=?", (source, doc_id)
            ).fetchone()
            if row is None:
                raise ValueError(f"document insert ignored but not found: {source}")
            count = conn.execute("SELECT COUNT(*) FROM chunks WHERE doc_id=?", (row["id"],)).fetchone()[0]
            return _doc(row, int(count)), False
        conn.execute("DELETE FROM chunks WHERE doc_id=?", (doc_id,))
        chunks = text_utils.chunk_text(text)
        for ordinal, chunk in enumerate(chunks):
            conn.execute(
                "INSERT INTO chunks (doc_id, ordinal, text) VALUES (?, ?, ?)",
                (doc_id, ordinal, chunk),
            )
    return get_document(doc_id), True


def delete_document(doc_id: str) -> bool:
    with _connect() as conn:
        cur = conn.execute("DELETE FROM documents WHERE id=?", (doc_id,))
        if cur.rowcount:
            conn.execute("DELETE FROM chunks WHERE doc_id=?", (doc_id,))
        return bool(cur.rowcount)


def all_chunks() -> list[dict[str, Any]]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT c.id AS chunk_id, c.doc_id, c.ordinal, c.text, "
            "d.title, d.source, d.kind, d.tags "
            "FROM chunks c JOIN documents d ON d.id=c.doc_id "
            "ORDER BY c.doc_id, c.ordinal"
        ).fetchall()
        return [dict(row) for row in rows]


def stats() -> dict[str, Any]:
    with _connect() as conn:
        docs = conn.execute("SELECT COUNT(*), COALESCE(SUM(char_count),0) FROM documents").fetchone()
        chunks = conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
        kinds = conn.execute(
            "SELECT kind, COUNT(*) AS n FROM documents GROUP BY kind ORDER BY n DESC"
        ).fetchall()
    return {
        "documents": int(docs[0]),
        "characters": int(docs[1]),
        "chunks": int(chunks),
        "by_kind": {str(r["kind"] or "text"): int(r["n"]) for r in kinds},
    }
