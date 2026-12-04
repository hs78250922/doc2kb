import json
import os
import tempfile
import threading
import unittest
import urllib.parse
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

# Isolate tests before importing application modules (config reads env at import).
os.environ["DOC2KB_DATA_DIR"] = tempfile.mkdtemp(prefix="doc2kb-tests-")

from fastapi.testclient import TestClient  # noqa: E402

from app import bm25, config, diagram, extract, main, ragflow, text_utils  # noqa: E402


class TextAndBM25Tests(unittest.TestCase):
    def test_chunking(self):
        text = ("راکتور C-6001 در دمای ۴۰۰ درجه کار میکند.\n\n" * 30)
        chunks = text_utils.chunk_text(text, size=140, overlap=20)
        self.assertTrue(chunks)
        self.assertLessEqual(max(len(c) for c in chunks), 140)
        self.assertTrue(all(c.strip() for c in chunks))

    def test_tokenizer_and_bm25(self):
        self.assertIn("400", text_utils.tokenize("دمای ۴۰۰ درجه"))
        index = bm25.BM25Index()
        index.build([
            {"title": "a", "text": "دمای راکتور C-6001 برابر 400 است"},
            {"title": "b", "text": "فشار پمپ P-6001 برابر 12 بار است"},
        ])
        hits = index.search("راکتور", k=2)
        self.assertTrue(hits)
        self.assertEqual(hits[0][1]["title"], "a")


class ExtractionTests(unittest.TestCase):
    def test_docx_and_excel(self):
        tmp = Path(tempfile.mkdtemp(prefix="doc2kb-files-"))
        import docx
        import pandas as pd

        doc_path = tmp / "report.docx"
        d = docx.Document()
        d.add_paragraph("دمای راکتور 400 درجه ثبت شد")
        table = d.add_table(rows=1, cols=2)
        table.cell(0, 0).text = "C-6001"
        table.cell(0, 1).text = "T-6001"
        d.save(doc_path)
        doc_text = extract.extract_file(doc_path)["text"]
        self.assertIn("دمای راکتور", doc_text)
        self.assertIn("C-6001 | T-6001", doc_text)

        xlsx_path = tmp / "tags.xlsx"
        pd.DataFrame({"tag": ["C-6001"], "value": ["400"]}).to_excel(xlsx_path, index=False)
        excel = extract.extract_file(xlsx_path)
        self.assertIn("# شیت:", excel["text"])
        self.assertIn("C-6001", excel["text"])
        self.assertEqual(excel["meta"]["kind"], "xlsx")

    def test_native_pdf(self):
        try:
            import pymupdf as fitz
        except ImportError:
            import fitz  # type: ignore

        tmp = Path(tempfile.mkdtemp(prefix="doc2kb-pdf-"))
        pdf_path = tmp / "native.pdf"
        doc = fitz.open()
        page = doc.new_page()
        page.insert_text((50, 50), "Reactor C-6001 temperature 400 C")
        doc.save(pdf_path)
        doc.close()
        result = extract.extract_file(pdf_path)
        self.assertIn("C-6001", result["text"])
        self.assertEqual(result["meta"]["ocr_pages"], 0)

    def test_diagram_layout(self):
        items = [
            {"text": "C-6001", "x": 10, "y": 10, "h": 12, "conf": 0.9},
            {"text": '1"-PL-6001-A1A', "x": 120, "y": 10, "h": 12, "conf": 0.9},
            {"text": "T-6001", "x": 10, "y": 50, "h": 12, "conf": 0.9},
            {"text": "400 C", "x": 120, "y": 50, "h": 12, "conf": 0.9},
        ]
        plain, meta, is_diagram = diagram.analyze(items)
        self.assertTrue(is_diagram)
        self.assertIn("C-6001", meta["equipment_tags"])
        self.assertTrue(any("PL-6001" in tag for tag in meta["line_tags"]))
        self.assertIn("C-6001 | ", plain)
        self.assertIn("تجهیزات شناسایی شده", diagram.diagram_text(plain, meta))


class APITests(unittest.TestCase):
    def test_health_formats_ingest_search_delete(self):
        with TestClient(main.app) as client:
            health = client.get("/health")
            self.assertEqual(health.status_code, 200)
            self.assertIn("ocr", health.json())
            formats = client.get("/api/formats").json()
            self.assertIn(".pdf", formats["extensions"])
            pair = client.get("/api/pair").json()
            self.assertIsInstance(pair["urls"], list)

            uid = uuid.uuid4().hex[:8]
            content = f"راکتور {uid} دمای 400 درجه دارد".encode("utf-8")
            uploaded = client.post(
                "/api/ingest",
                files=[("files", (f"report-{uid}.txt", content, "text/plain"))],
                data={"tags": "تست, راکتور"},
            )
            self.assertEqual(uploaded.status_code, 200, uploaded.text)
            result = uploaded.json()["results"][0]
            self.assertEqual(result["status"], "ok", result)
            doc = result["document"]

            duplicate = client.post(
                "/api/ingest",
                files=[("files", (f"report-{uid}.txt", content, "text/plain"))],
            ).json()["results"][0]
            self.assertEqual(duplicate["status"], "duplicate")

            found = client.post("/api/search", json={"query": uid, "k": 3}).json()
            self.assertGreaterEqual(found["count"], 1)
            self.assertTrue(any(r["doc_id"] == doc["id"] for r in found["results"]))

            detail = client.get(f"/api/documents/{doc['id']}")
            self.assertEqual(detail.status_code, 200)
            self.assertIn(uid, detail.json()["text"])

            exported = client.get("/api/export/jsonl")
            self.assertEqual(exported.status_code, 200)
            self.assertIn(uid, exported.text)

            deleted = client.delete(f"/api/documents/{doc['id']}")
            self.assertEqual(deleted.status_code, 200)
            self.assertEqual(client.get(f"/api/documents/{doc['id']}").status_code, 404)

    def test_folder_scan(self):
        uid = uuid.uuid4().hex[:8]
        folder = Path(tempfile.mkdtemp(prefix="doc2kb-scan-"))
        (folder / f"note-{uid}.txt").write_text(
            f"نقشه {uid} شامل E-6006 و T-6002 است", encoding="utf-8"
        )
        with TestClient(main.app) as client:
            scanned = client.post(
                "/api/ingest/path",
                json={"path": str(folder), "recursive": True, "tags": "اسکن پوشه"},
            )
            self.assertEqual(scanned.status_code, 200, scanned.text)
            self.assertEqual(len(scanned.json()["added"]), 1)
            found = client.post("/api/search", json={"query": uid, "k": 3}).json()
            self.assertTrue(any(uid in (r["text"] or "") for r in found["results"]))


class _FakeRagFlowHandler(BaseHTTPRequestHandler):
    state = {"created": False, "doc_run": "RUNNING"}

    def log_message(self, *args):
        pass

    def _json(self, payload, status=200):
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        if path.endswith("/chunks") and "documents/doc1" in path:
            self._json({"code": 0, "total": 2, "data": [
                {"content": "راکتور C-6001 دمای 400 درجه"},
                {"content": "تگ T-6001 ثبت شد"},
            ]})
        elif path == "/api/v1/datasets":
            if _FakeRagFlowHandler.state["created"]:
                self._json({"code": 0, "data": [{"id": "ds1", "name": "doc2kb-test"}]})
            else:
                self._json({"code": 0, "data": []})
        elif path == "/api/v1/datasets/ds1/documents":
            run = _FakeRagFlowHandler.state["doc_run"]
            if run == "RUNNING":
                _FakeRagFlowHandler.state["doc_run"] = "DONE"
            self._json({"code": 0, "data": [{"id": "doc1", "run": run}]})
        else:
            self._json({"code": 102, "message": "not found"}, 404)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0) or 0)
        if length:
            self.rfile.read(length)
        path = urllib.parse.urlparse(self.path).path
        if path == "/api/v1/datasets":
            _FakeRagFlowHandler.state["created"] = True
            self._json({"code": 0, "data": {"id": "ds1", "name": "doc2kb-test"}})
        elif path == "/api/v1/datasets/ds1/documents":
            self._json({"code": 0, "data": [{"id": "doc1", "run": "UNSTART"}]})
        elif path == "/api/v1/datasets/ds1/chunks":
            self._json({"code": 0})
        else:
            self._json({"code": 102, "message": "not found"}, 404)


class RagFlowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), _FakeRagFlowHandler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls._old = (
            config.RAGFLOW_URL, config.RAGFLOW_API_KEY, config.RAGFLOW_DATASET,
            config.RAGFLOW_PDF_MODE, config.RAGFLOW_TIMEOUT, config.RAGFLOW_POLL,
        )
        config.RAGFLOW_URL = f"http://127.0.0.1:{cls.server.server_address[1]}"
        config.RAGFLOW_API_KEY = "test-key"
        config.RAGFLOW_DATASET = "doc2kb-test"
        config.RAGFLOW_PDF_MODE = "always"
        config.RAGFLOW_TIMEOUT = 30
        config.RAGFLOW_POLL = 0.05

    @classmethod
    def tearDownClass(cls):
        (
            config.RAGFLOW_URL, config.RAGFLOW_API_KEY, config.RAGFLOW_DATASET,
            config.RAGFLOW_PDF_MODE, config.RAGFLOW_TIMEOUT, config.RAGFLOW_POLL,
        ) = cls._old
        cls.server.shutdown()
        cls.server.server_close()

    @staticmethod
    def _make_pdf(path):
        try:
            import pymupdf as fitz
        except ImportError:
            import fitz
        doc = fitz.open()
        page = doc.new_page()
        page.insert_text((50, 50), "Scanned C-6001 tag")
        doc.save(path)
        doc.close()

    def test_ragflow_deep_parse(self):
        self.assertTrue(ragflow.configured())
        tmp = Path(tempfile.mkdtemp(prefix="doc2kb-rf-"))
        pdf_path = tmp / "scan.pdf"
        self._make_pdf(pdf_path)
        result = extract.extract_file(pdf_path)
        self.assertEqual(result["meta"]["parser"], "ragflow")
        self.assertIn("راکتور C-6001", result["text"])
        self.assertEqual(result["meta"]["ragflow_chunks"], 2)

    def test_fallback_to_local_engine(self):
        original_url = config.RAGFLOW_URL
        try:
            config.RAGFLOW_URL = "http://127.0.0.1:1"
            tmp = Path(tempfile.mkdtemp(prefix="doc2kb-rf2-"))
            pdf_path = tmp / "scan.pdf"
            self._make_pdf(pdf_path)
            result = extract.extract_file(pdf_path)
            self.assertNotEqual(result["meta"].get("parser"), "ragflow")
            self.assertIn("C-6001", result["text"])
            self.assertTrue(any("RAGFlow" in w for w in result["warnings"]))
        finally:
            config.RAGFLOW_URL = original_url


if __name__ == "__main__":
    unittest.main()
