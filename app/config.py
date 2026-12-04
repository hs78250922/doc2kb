from __future__ import annotations

import os
import sys
from pathlib import Path

# When frozen (PyInstaller one-file EXE) keep data next to the executable
# instead of inside the temporary extraction directory.
ROOT = (
    Path(sys.executable).resolve().parent
    if getattr(sys, "frozen", False)
    else Path(__file__).resolve().parents[1]
)
PORT = int(os.getenv("PORT", "8000"))
DATA_DIR = Path(os.getenv("DOC2KB_DATA_DIR", ROOT / "data")).expanduser().resolve()
UPLOAD_DIR = DATA_DIR / "uploads"
DB_PATH = DATA_DIR / "doc2kb.db"
STATIC_DIR = Path(__file__).resolve().parent / "static"

OCR_LANG = os.getenv("DOC2KB_OCR_LANG", "fa")
OCR_MIN_CONF = float(os.getenv("DOC2KB_OCR_MIN_CONF", "0.45"))
PDF_DPI = int(os.getenv("DOC2KB_PDF_DPI", "200"))
PDF_MIN_TEXT = int(os.getenv("DOC2KB_PDF_MIN_TEXT", "40"))
OCR_MAX_SIDE = int(os.getenv("DOC2KB_OCR_MAX_SIDE", "2600"))

MAX_UPLOAD_BYTES = int(os.getenv("DOC2KB_MAX_UPLOAD_MB", "100")) * 1024 * 1024
MAX_FILES_PER_REQUEST = int(os.getenv("DOC2KB_MAX_FILES", "30"))
MAX_SHEET_ROWS = int(os.getenv("DOC2KB_MAX_SHEET_ROWS", "3000"))

CHUNK_SIZE = int(os.getenv("DOC2KB_CHUNK_SIZE", "900"))
CHUNK_OVERLAP = int(os.getenv("DOC2KB_CHUNK_OVERLAP", "150"))


def ensure_dirs() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
