"""Optional RAGFlow (https://github.com/infiniflow/ragflow) deep-parsing adapter.

When ``DOC2KB_RAGFLOW_URL`` and ``DOC2KB_RAGFLOW_API_KEY`` are set, scanned
PDFs and images are parsed by RAGFlow's DeepDOC pipeline (layout and table
recognition) through its HTTP API. Without those variables everything stays
fully local and this module is never contacted.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any

from . import config

PAGE_SIZE = 100


class RagFlowError(RuntimeError):
    pass


def configured() -> bool:
    return bool(config.RAGFLOW_URL and config.RAGFLOW_API_KEY)


def status() -> dict[str, Any]:
    return {
        "configured": configured(),
        "url": config.RAGFLOW_URL or None,
        "dataset": config.RAGFLOW_DATASET if configured() else None,
        "pdf_mode": config.RAGFLOW_PDF_MODE,
        "timeout": config.RAGFLOW_TIMEOUT,
    }


def _headers(extra: dict[str, str] | None = None) -> dict[str, str]:
    headers = {"Authorization": f"Bearer {config.RAGFLOW_API_KEY}"}
    headers.update(extra or {})
    return headers


def _request(
    method: str,
    url: str,
    *,
    headers: dict[str, str],
    data: bytes | None = None,
    timeout: float = 60.0,
) -> dict[str, Any]:
    request = urllib.request.Request(url, data=data, method=method)
    request.add_header("Accept", "application/json")
    for key, value in headers.items():
        request.add_header(key, value)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:300]
        raise RagFlowError(f"HTTP {exc.code} from RAGFlow: {detail}") from exc
    except urllib.error.URLError as exc:
        raise RagFlowError(
            f"cannot reach RAGFlow at {config.RAGFLOW_URL}: {exc.reason}"
        ) from exc
    try:
        payload = json.loads(body)
    except ValueError as exc:
        raise RagFlowError("RAGFlow returned a non-JSON response") from exc
    if payload.get("code") not in (0, None):
        raise RagFlowError(
            f"RAGFlow error {payload.get('code')}: {payload.get('message')}"
        )
    return payload


def _dataset_id() -> str:
    name = urllib.parse.quote(config.RAGFLOW_DATASET)
    payload = _request(
        "GET",
        f"{config.RAGFLOW_URL}/api/v1/datasets?name={name}",
        headers=_headers(),
    )
    rows = payload.get("data") or []
    if rows:
        return str(rows[0]["id"])
    body = json.dumps({
        "name": config.RAGFLOW_DATASET,
        "chunk_method": "naive",
        "parser_config": {"layout_recognize": "DeepDOC"},
    }).encode()
    payload = _request(
        "POST",
        f"{config.RAGFLOW_URL}/api/v1/datasets",
        headers=_headers({"Content-Type": "application/json"}),
        data=body,
    )
    data = payload.get("data") or {}
    if not data.get("id"):
        raise RagFlowError("dataset creation returned no id")
    return str(data["id"])


def _upload(dataset_id: str, filename: str, data: bytes) -> str:
    boundary = f"----doc2kb{uuid.uuid4().hex}"
    safe_name = filename.replace('"', "'")
    head = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{safe_name}"\r\n'
        f"Content-Type: application/octet-stream\r\n\r\n"
    ).encode()
    body = head + data + f"\r\n--{boundary}--\r\n".encode()
    payload = _request(
        "POST",
        f"{config.RAGFLOW_URL}/api/v1/datasets/{dataset_id}/documents",
        headers=_headers({"Content-Type": f"multipart/form-data; boundary={boundary}"}),
        data=body,
        timeout=120.0,
    )
    rows = payload.get("data") or []
    if not rows or not rows[0].get("id"):
        raise RagFlowError("upload returned no document id")
    return str(rows[0]["id"])


def _start_parse(dataset_id: str, doc_id: str) -> None:
    body = json.dumps({"document_ids": [doc_id]}).encode()
    _request(
        "POST",
        f"{config.RAGFLOW_URL}/api/v1/datasets/{dataset_id}/chunks",
        headers=_headers({"Content-Type": "application/json"}),
        data=body,
    )


def _document_run(dataset_id: str, doc_id: str) -> str:
    payload = _request(
        "GET",
        f"{config.RAGFLOW_URL}/api/v1/datasets/{dataset_id}/documents"
        f"?page=1&page_size={PAGE_SIZE}",
        headers=_headers(),
    )
    for row in payload.get("data") or []:
        if str(row.get("id")) == doc_id:
            return str(row.get("run") or "UNSTART")
    raise RagFlowError("uploaded document disappeared from the dataset")


def _wait_done(dataset_id: str, doc_id: str) -> None:
    deadline = time.monotonic() + config.RAGFLOW_TIMEOUT
    while time.monotonic() < deadline:
        run = _document_run(dataset_id, doc_id)
        if run == "DONE":
            return
        if run in {"FAIL", "CANCEL"}:
            raise RagFlowError(f"RAGFlow parse finished with status {run}")
        time.sleep(max(0.05, config.RAGFLOW_POLL))
    raise RagFlowError(f"RAGFlow parse timed out after {config.RAGFLOW_TIMEOUT}s")


def _fetch_chunks(dataset_id: str, doc_id: str) -> list[str]:
    contents: list[str] = []
    page = 1
    while True:
        payload = _request(
            "GET",
            f"{config.RAGFLOW_URL}/api/v1/datasets/{dataset_id}"
            f"/documents/{doc_id}/chunks?page={page}&page_size={PAGE_SIZE}",
            headers=_headers(),
        )
        rows = payload.get("data") or []
        contents.extend(str(row.get("content") or "") for row in rows)
        total = payload.get("total")
        if total is not None:
            if page * PAGE_SIZE >= int(total):
                break
        elif len(rows) < PAGE_SIZE:
            break
        page += 1
    return contents


def extract_document(path: str | Path) -> tuple[str, dict[str, Any], list[str]]:
    """Parse one local file with RAGFlow; return ``(text, meta, warnings)``."""
    p = Path(path)
    data = p.read_bytes()
    dataset_id = _dataset_id()
    doc_id = _upload(dataset_id, p.name, data)
    _start_parse(dataset_id, doc_id)
    _wait_done(dataset_id, doc_id)
    chunks = _fetch_chunks(dataset_id, doc_id)
    text = "\n\n".join(chunk for chunk in chunks if chunk.strip()).strip()
    if not text:
        raise RagFlowError("RAGFlow produced no text chunks")
    meta = {
        "parser": "ragflow",
        "ragflow_dataset": config.RAGFLOW_DATASET,
        "ragflow_document_id": doc_id,
        "ragflow_chunks": len(chunks),
    }
    return text, meta, []
