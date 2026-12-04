"""Extract text from PDF, Excel, Word, images and plain text documents.

Native text is preferred. Scanned PDFs and images fall back to local PaddleOCR;
OCR boxes from drawings are converted into layout-aware text by :mod:`diagram`.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from . import config, diagram, ocr

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}
EXCEL_EXT = {".xlsx", ".xlsm", ".xls"}
TEXT_EXT = {".txt", ".md", ".markdown", ".csv", ".tsv", ".json", ".yaml", ".yml", ".log"}
SUPPORTED = {".pdf", ".docx", ".doc"} | IMAGE_EXT | EXCEL_EXT | TEXT_EXT


def supported_extensions() -> list[str]:
    return sorted(SUPPORTED)


def _clean(text: str) -> str:
    text = re.sub(r"\r\n?", "\n", text or "")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{4,}", "\n\n\n", text)
    return text.strip()


def _extract_pdf(path: Path, mode: str) -> tuple[str, dict[str, Any], list[str]]:
    try:
        import pymupdf as fitz  # PyMuPDF 2.x
    except ImportError:  # older wheels
        try:
            import fitz  # type: ignore
        except ImportError as exc:
            raise RuntimeError("PDF support needs PyMuPDF: pip install pymupdf") from exc
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError("PDF support needs PyMuPDF: pip install pymupdf") from exc

    parts: list[str] = []
    warnings: list[str] = []
    diagrams: list[dict[str, Any]] = []
    ocr_pages = 0
    page_count = 0
    with fitz.open(str(path)) as doc:
        page_count = doc.page_count
        for page_no, page in enumerate(doc, start=1):
            native = page.get_text("text") or ""
            if len(native.strip()) >= config.PDF_MIN_TEXT:
                parts.append(f"[صفحه {page_no}]\n{native}" if len(doc) > 1 else native)
                continue
            try:
                pixmap = page.get_pixmap(dpi=config.PDF_DPI, alpha=False)
                from PIL import Image

                image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
                items = ocr.ocr_pil(image)
                plain, meta, looks_diagram = diagram.analyze(items)
                use_diagram = mode == "diagram" or (mode == "auto" and looks_diagram)
                part = diagram.diagram_text(plain, meta) if use_diagram else plain
                if not part.strip():
                    raise ValueError("OCR متنی پیدا نکرد")
                parts.append(f"[صفحه {page_no}]\n{part}")
                ocr_pages += 1
                if use_diagram:
                    diagrams.append({"page": page_no, **meta})
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"صفحه {page_no}: OCR ناموفق ({exc}). {ocr.INSTALL_HINT}")
                if native.strip():
                    parts.append(f"[صفحه {page_no}]\n{native}")
    return "\n\n".join(parts), {"pages": page_count, "ocr_pages": ocr_pages,
                                "diagrams": diagrams}, warnings


def _extract_image(path: Path, mode: str) -> tuple[str, dict[str, Any], list[str]]:
    pages = ocr.ocr_image_file(path)
    parts: list[str] = []
    diagrams: list[dict[str, Any]] = []
    for page_no, items in enumerate(pages, start=1):
        plain, meta, looks_diagram = diagram.analyze(items)
        use_diagram = mode == "diagram" or (mode == "auto" and looks_diagram)
        part = diagram.diagram_text(plain, meta) if use_diagram else plain
        if len(pages) > 1:
            part = f"[تصویر {page_no}]\n{part}"
        parts.append(part)
        if use_diagram:
            diagrams.append({"page": page_no, **meta})
    meta = {
        "pages": len(pages),
        "ocr_pages": len(pages),
        "diagrams": diagrams,
        "detected_mode": "diagram" if diagrams else "document",
    }
    return "\n\n".join(parts), meta, []


def _extract_excel(path: Path) -> tuple[str, dict[str, Any], list[str]]:
    try:
        import pandas as pd
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError("Excel support needs pandas/openpyxl/xlrd") from exc
    try:
        book = pd.read_excel(path, sheet_name=None, dtype=str)
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"Excel خوانده نشد: {exc}") from exc
    parts: list[str] = []
    truncated: list[str] = []
    for name, frame in book.items():
        if len(frame) > config.MAX_SHEET_ROWS:
            frame = frame.head(config.MAX_SHEET_ROWS)
            truncated.append(str(name))
        csv = frame.fillna("").to_csv(index=False)
        parts.append(f"# شیت: {name}\n{csv}")
    warnings = ["شیتهای زیر به دلیل حجم زیاد کوتاه شدند: " + ", ".join(truncated)] if truncated else []
    meta = {"sheets": [str(k) for k in book.keys()], "truncated_sheets": truncated}
    return "\n\n".join(parts), meta, warnings


def _extract_docx(path: Path) -> str:
    try:
        import docx  # python-docx
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError("Word support needs python-docx: pip install python-docx") from exc
    document = docx.Document(str(path))
    parts = [p.text for p in document.paragraphs if p.text and p.text.strip()]
    for table in document.tables:
        for row in table.rows:
            parts.append(" | ".join(cell.text.strip() for cell in row.cells))
    return "\n".join(parts)


def _extract_doc(path: Path) -> tuple[str, dict[str, Any], list[str]]:
    errors: list[str] = []
    if shutil.which("soffice"):
        with tempfile.TemporaryDirectory() as tmp:
            try:
                subprocess.run(
                    ["soffice", "--headless", "--convert-to", "docx", "--outdir", tmp, str(path)],
                    check=True, capture_output=True, timeout=180,
                )
                converted = Path(tmp) / f"{path.stem}.docx"
                if converted.exists():
                    return _extract_docx(converted), {"converter": "libreoffice"}, []
            except Exception as exc:  # noqa: BLE001
                errors.append(str(exc))
    if shutil.which("antiword"):
        try:
            out = subprocess.run(
                ["antiword", str(path)], capture_output=True, text=True,
                errors="ignore", timeout=120, check=True,
            ).stdout
            return out, {"converter": "antiword"}, []
        except Exception as exc:  # noqa: BLE001
            errors.append(str(exc))
    raise RuntimeError(
        "برای خواندن فایل .doc لازم است LibreOffice (soffice) یا antiword نصب شود؛ "
        "یا فایل را به .docx تبدیل کنید. " + " | ".join(errors)
    )


def _extract_text(path: Path) -> tuple[str, dict[str, Any], list[str]]:
    raw = path.read_bytes()
    for encoding in ("utf-8-sig", "utf-8", "cp1256", "cp1252"):
        try:
            return raw.decode(encoding), {"encoding": encoding}, []
        except UnicodeDecodeError:
            continue
    return (raw.decode("utf-8", errors="replace"),
            {"encoding": "utf-8/replace"},
            ["کدگذاری فایل نامشخص بود؛ با جایگزینی کاراکتر خوانده شد."])


def extract_file(path: str | Path, mode: str = "auto") -> dict[str, Any]:
    """Return ``{"text", "meta", "warnings"}`` for one supported local file."""
    p = Path(path).expanduser()
    if not p.is_file():
        raise FileNotFoundError(f"document not found: {p}")
    suffix = p.suffix.lower()
    if suffix not in SUPPORTED:
        raise ValueError(f"unsupported type {suffix or '(none)'}; supported: "
                         f"{', '.join(supported_extensions())}")
    if mode not in {"auto", "document", "diagram"}:
        raise ValueError("mode must be auto, document or diagram")

    warnings: list[str] = []
    if suffix == ".pdf":
        text, meta, warnings = _extract_pdf(p, mode)
    elif suffix in IMAGE_EXT:
        text, meta, warnings = _extract_image(p, mode)
    elif suffix in EXCEL_EXT:
        text, meta, warnings = _extract_excel(p)
    elif suffix == ".docx":
        text, meta, warnings = _extract_docx(p), {}, []
    elif suffix == ".doc":
        text, meta, warnings = _extract_doc(p)
    else:
        text, meta, warnings = _extract_text(p)

    text = _clean(text)
    if not text.strip():
        hint = f" {ocr.INSTALL_HINT}" if suffix in IMAGE_EXT or suffix == ".pdf" else ""
        raise ValueError(f"no extractable text in {p.name}.{hint}")

    meta["kind"] = suffix.lstrip(".")
    meta["requested_mode"] = mode
    meta.setdefault("detected_mode", "diagram" if meta.get("diagrams") else "document")
    meta["mode"] = "diagram" if mode == "diagram" else meta["detected_mode"]
    meta["char_count"] = len(text)
    return {"text": text, "meta": meta, "warnings": warnings}
