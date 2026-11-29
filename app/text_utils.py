"""Normalisation, tokenisation and chunking shared by ingestion and BM25."""

from __future__ import annotations

import re

from . import config

_DIGITS = str.maketrans({
    "۰": "0", "۱": "1", "۲": "2", "۳": "3", "۴": "4",
    "۵": "5", "۶": "6", "۷": "7", "۸": "8", "۹": "9",
    "٠": "0", "١": "1", "٢": "2", "٣": "3", "٤": "4",
    "٥": "5", "٦": "6", "٧": "7", "٨": "8", "٩": "9",
})
_DIACRITICS = re.compile(r"[\u064b-\u065f\u0670]")
_WORD = re.compile(r"[A-Za-z0-9_\u0600-\u06ff]+")

STOPWORDS = {
    "و", "در", "به", "از", "با", "بر", "این", "آن", "که", "است", "are", "was",
    "برای", "تا", "برای", "or", "and", "the", "of", "to", "in", "for", "with",
    "una", "ها", "یک", "یکی", "هم", "همچنین", "اما", "اگر", "پس",
    "this", "that", "these", "those", "it", "is", "be", "by", "on", "at",
}


def normalize(text: str) -> str:
    text = (text or "").translate(_DIGITS)
    text = text.replace("ي", "ی").replace("ك", "ک")
    text = _DIACRITICS.sub("", text)
    return text.lower()


def tokenize(text: str) -> list[str]:
    tokens = []
    for token in _WORD.findall(normalize(text)):
        if len(token) < 2 or token in STOPWORDS:
            continue
        tokens.append(token)
    return tokens


def chunk_text(text: str, size: int | None = None, overlap: int | None = None) -> list[str]:
    """Split text into overlapping retrieval chunks, preferring paragraph breaks."""
    size = int(size or config.CHUNK_SIZE)
    overlap = config.CHUNK_OVERLAP if overlap is None else int(overlap)
    overlap = max(0, min(overlap, size - 1))
    text = re.sub(r"\r\n?", "\n", text or "").strip()
    if not text:
        return []

    units: list[str] = []
    for paragraph in re.split(r"\n{2,}", text):
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        if len(paragraph) <= size:
            units.append(paragraph)
            continue
        for piece in re.split(r"(?<=[.!?۔؛])\s+", paragraph):
            piece = piece.strip()
            if not piece:
                continue
            while len(piece) > size:
                units.append(piece[:size])
                piece = piece[size - overlap:] if overlap else piece[size:]
            if piece:
                units.append(piece)

    chunks: list[str] = []
    buffer = ""
    for unit in units:
        if not buffer:
            buffer = unit
        elif len(buffer) + 1 + len(unit) <= size:
            buffer += "\n" + unit
        else:
            chunks.append(buffer.strip())
            tail = buffer[-overlap:] if overlap else ""
            buffer = (tail + "\n" + unit).strip() if tail else unit
    if buffer:
        chunks.append(buffer.strip())
    return [c for c in chunks if c]


def snippet(text: str, query: str, width: int = 260) -> str:
    """Return a short extract centred on the first query term found."""
    text = text or ""
    positions = [text.lower().find(t) for t in tokenize(query)]
    positions = [p for p in positions if p >= 0]
    start = max(0, min(positions) - 70) if positions else 0
    end = min(len(text), start + width)
    out = text[start:end].strip()
    return ("…" if start else "") + out + ("…" if end < len(text) else "")
