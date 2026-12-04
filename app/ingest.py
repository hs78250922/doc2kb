"""Orchestration: file bytes / local folder -> extracted text -> BM25 knowledge base."""

from __future__ import annotations

import hashlib
import re
import uuid
from pathlib import Path
from typing import Any

from . import config, db, extract, kb

MAX_SCAN_FILES = 3_000
MAX_SCAN_REPORT = 50


def _safe_name(name: str) -> str:
    name = Path(name or "document").name
    name = re.sub(r"[^A-Za-z0-9_.\-\u0600-\u06FF ]+", "_", name).strip(" ._")
    return name[:120] or "document.txt"


def ingest_bytes(
    filename: str,
    data: bytes,
    title: str | None = None,
    tags: str = "",
    mode: str = "auto",
    rebuild: bool = True,
) -> dict[str, Any]:
    name = _safe_name(filename)
    suffix = Path(name).suffix.lower()
    if suffix not in extract.SUPPORTED:
        raise ValueError(f"unsupported type {suffix or '(none)'}; supported: "
                         f"{', '.join(extract.supported_extensions())}")
    if len(data) > config.MAX_UPLOAD_BYTES:
        raise ValueError(f"file exceeds {config.MAX_UPLOAD_BYTES // (1024 * 1024)} MB limit")
    if not data:
        raise ValueError("empty file")

    digest = hashlib.sha256(data).hexdigest()[:16]
    source = f"upload:{digest}:{name}"
    existing = db.get_by_source(source)
    if existing is not None:
        return {"status": "duplicate", "document": existing,
                "warnings": ["سابقهٔ این فایل قبلاً در دانشنامه موجود است."],
                "meta": existing.get("meta") or {}}

    config.ensure_dirs()
    stored = config.UPLOAD_DIR / f"{digest}_{name}"
    created_file = not stored.exists()
    if created_file:
        stored.write_bytes(data)
    try:
        result = extract.extract_file(stored, mode=mode)
        payload = {
            "id": uuid.uuid4().hex,
            "title": title or Path(name).stem,
            "source": source,
            "kind": result["meta"].get("kind") or suffix.lstrip("."),
            "mode": result["meta"].get("mode") or mode,
            "text": result["text"],
            "tags": tags,
            "meta": {**result["meta"], "stored_path": str(stored), "original_name": name},
        }
        doc, created = kb.add_document(payload, rebuild=rebuild)
        return {
            "status": "ok" if created else "duplicate",
            "document": doc,
            "warnings": result["warnings"],
            "meta": result["meta"],
        }
    except Exception:
        if created_file:
            stored.unlink(missing_ok=True)
        raise


def ingest_path(
    path: str | Path,
    recursive: bool = True,
    tags: str = "",
    mode: str = "auto",
) -> dict[str, Any]:
    root = Path(path).expanduser().resolve()
    if not root.is_dir():
        raise FileNotFoundError(f"folder not found: {root}")
    pattern = "**/*" if recursive else "*"
    files: list[Path] = []
    for candidate in root.glob(pattern):
        try:
            if candidate.is_file():
                files.append(candidate)
        except OSError:  # noqa: BLE001 - broken symlink
            continue
        if len(files) >= MAX_SCAN_FILES:
            break
    files.sort()

    added: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []
    errors: list[dict[str, str]] = []
    already = 0
    for p in files:
        suffix = p.suffix.lower()
        if suffix not in extract.SUPPORTED:
            continue
        try:
            size = p.stat().st_size
            if size > config.MAX_UPLOAD_BYTES:
                if len(skipped) < MAX_SCAN_REPORT:
                    skipped.append({"path": str(p), "reason": "file exceeds size limit"})
                continue
            stat = p.stat()
            source = f"path:{p}:{stat.st_mtime_ns}:{size}"
            if db.get_by_source(source) is not None:
                already += 1
                continue
            result = extract.extract_file(p, mode=mode)
            payload = {
                "id": uuid.uuid4().hex,
                "title": p.stem,
                "source": source,
                "kind": result["meta"].get("kind") or suffix.lstrip("."),
                "mode": result["meta"].get("mode") or mode,
                "text": result["text"],
                "tags": tags,
                "meta": {**result["meta"], "path": str(p)},
            }
            doc, created = kb.add_document(payload, rebuild=False)
            if created:
                added.append(doc)
            else:
                already += 1
        except Exception as exc:  # noqa: BLE001 - one bad file must not stop the scan
            if len(errors) < MAX_SCAN_REPORT:
                errors.append({"path": str(p), "error": str(exc)})

    if added:
        kb.rebuild()

    return {
        "root": str(root),
        "files_found": len(files),
        "added": added,
        "already_indexed": already,
        "skipped": skipped,
        "errors": errors,
        "truncated": len(files) >= MAX_SCAN_FILES,
    }
