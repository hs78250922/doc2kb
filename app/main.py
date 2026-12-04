"""FastAPI application: upload documents/diagrams, index them, search the KB."""

from __future__ import annotations

import json
import socket
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import __version__, config, db, extract, ingest, kb, ocr

@asynccontextmanager
async def lifespan(_: FastAPI):
    db.init_db()
    kb.rebuild()
    yield


app = FastAPI(title="Document-to-Knowledge", version=__version__, lifespan=lifespan)
# The Android client runs on a phone and talks to this LAN service over HTTP.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.mount("/static", StaticFiles(directory=config.STATIC_DIR), name="static")


class PathIngestRequest(BaseModel):
    path: str
    recursive: bool = True
    tags: str = ""
    mode: str = "auto"


class SearchRequest(BaseModel):
    query: str
    k: int = Field(default=5, ge=1, le=50)


def _check_mode(mode: str) -> str:
    if mode not in {"auto", "document", "diagram"}:
        raise HTTPException(status_code=400, detail="mode must be auto, document or diagram")
    return mode


@app.get("/")
def index() -> FileResponse:
    return FileResponse(config.STATIC_DIR / "index.html")


@app.get("/health")
def health() -> dict[str, Any]:
    return {
        "ok": True,
        "version": __version__,
        "data_dir": str(config.DATA_DIR),
        "knowledge": kb.stats(),
        "ocr": ocr.status(),
    }


@app.get("/api/pair")
def pair() -> dict[str, Any]:
    """Suggested LAN URLs for the Android client on the same Wi-Fi."""
    ips: list[str] = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            ips.append(sock.getsockname()[0])
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = str(info[4][0])
            if ip not in ips and not ip.startswith("127."):
                ips.append(ip)
    except OSError:
        pass
    return {
        "urls": [f"http://{ip}:{config.PORT}" for ip in ips],
        "port": config.PORT,
        "note": "روی گوشی همان Wi-Fi آدرس LAN را وارد کن؛ سرویس با --host 0.0.0.0 اجرا شود.",
    }


@app.get("/api/formats")
def formats() -> dict[str, Any]:
    return {
        "extensions": extract.supported_extensions(),
        "ocr": ocr.status(),
        "max_upload_mb": config.MAX_UPLOAD_BYTES // (1024 * 1024),
        "max_files": config.MAX_FILES_PER_REQUEST,
    }


@app.get("/api/ocr/status")
def ocr_status() -> dict[str, Any]:
    return ocr.status()


@app.post("/api/ingest")
async def api_ingest(
    files: list[UploadFile] = File(...),
    title: str | None = Form(None),
    tags: str = Form(""),
    mode: str = Form("auto"),
) -> dict[str, Any]:
    _check_mode(mode)
    if len(files) > config.MAX_FILES_PER_REQUEST:
        raise HTTPException(status_code=400, detail=f"max {config.MAX_FILES_PER_REQUEST} files per request")
    results: list[dict[str, Any]] = []
    for upload in files:
        data = await upload.read()
        name = upload.filename or "document"
        try:
            result = ingest.ingest_bytes(name, data, title=title, tags=tags, mode=mode,
                                         rebuild=False)
            results.append({"filename": name, **result})
        except Exception as exc:  # noqa: BLE001 - report per-file failures
            results.append({"filename": name, "status": "error", "error": str(exc)})
    if any(r.get("status") == "ok" for r in results):
        kb.rebuild()
    return {"results": results, "stats": kb.stats()}


@app.post("/api/ingest/path")
def api_ingest_path(request: PathIngestRequest) -> dict[str, Any]:
    _check_mode(request.mode)
    try:
        summary = ingest.ingest_path(request.path, recursive=request.recursive,
                                    tags=request.tags, mode=request.mode)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {**summary, "stats": kb.stats()}


@app.post("/api/search")
def api_search(request: SearchRequest) -> dict[str, Any]:
    results = kb.search(request.query, k=request.k)
    return {"query": request.query, "count": len(results), "results": results}


@app.get("/api/documents")
def api_documents(limit: int = 200) -> dict[str, Any]:
    # The full text is intentionally omitted from the list response.
    documents = []
    for doc in db.list_documents(limit):
        documents.append({k: v for k, v in doc.items() if k != "text"})
    return {"documents": documents, "stats": kb.stats()}


@app.get("/api/documents/{doc_id}")
def api_document(doc_id: str) -> dict[str, Any]:
    doc = db.get_document(doc_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="document not found")
    return doc


@app.delete("/api/documents/{doc_id}")
def api_delete_document(doc_id: str) -> dict[str, Any]:
    if not kb.delete_document(doc_id):
        raise HTTPException(status_code=404, detail="document not found")
    return {"ok": True, "stats": kb.stats()}


@app.post("/api/reindex")
def api_reindex() -> dict[str, Any]:
    kb.rebuild()
    return {"ok": True, **kb.stats()}


@app.get("/api/export/jsonl")
def api_export_jsonl() -> StreamingResponse:
    lines = []
    for doc in db.list_documents(limit=1000):
        lines.append(json.dumps({
            "id": doc["id"],
            "title": doc["title"],
            "text": doc["text"],
            "source": doc["source"],
            "kind": doc["kind"],
            "tags": doc["tags"],
            "meta": doc.get("meta") or {},
        }, ensure_ascii=False))
    content = ("\n".join(lines) + "\n") if lines else ""
    return StreamingResponse(
        iter([content]),
        media_type="application/jsonl",
        headers={"Content-Disposition": 'attachment; filename="doc2kb_knowledge.jsonl"'},
    )
