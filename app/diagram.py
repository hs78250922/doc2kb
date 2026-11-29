"""Layout-aware conversion of OCR boxes into diagram-friendly text.

P&ID/PFD drawings are mostly short labels scattered across the page. Plain
reading order loses the relationship between a tag and its neighbours, so we
keep line grouping and add an entity summary to the indexed text.
"""

from __future__ import annotations

import re
import statistics
from typing import Any

TAG_RE = re.compile(
    r"\b(?:[A-Z]{1,3}[-_]?\d{2,5}[A-Za-z]?(?:\s*/\s*[A-Za-z0-9]+)?)\b"
)
LINE_RE = re.compile(
    r'\b\d{1,2}"?\s*[-_]\s*[A-Z]{1,6}\s*[-_]\s*\d{2,5}(?:\s*[-_]\s*[A-Za-z0-9]+)*\b'
)


def layout_lines(items: list[dict[str, Any]]) -> list[str]:
    """Group positioned OCR items into visual lines, then sort left-to-right."""
    ordered = sorted(items, key=lambda item: (float(item.get("y", 0)), float(item.get("x", 0))))
    heights = [float(i["h"]) for i in ordered if i.get("h")]
    tolerance = max(8.0, statistics.median(heights) * 0.9) if heights else 12.0

    lines: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []
    anchor: float | None = None
    for item in ordered:
        y = float(item.get("y", 0))
        if anchor is None or abs(y - anchor) <= tolerance:
            current.append(item)
            anchor = y if anchor is None else anchor
        else:
            lines.append(current)
            current = [item]
            anchor = y
    if current:
        lines.append(current)

    out = []
    for line in lines:
        line.sort(key=lambda item: float(item.get("x", 0)))
        out.append(" | ".join(str(i.get("text") or "").strip() for i in line if i.get("text")))
    return [line for line in out if line.strip(" |")]


def analyze(items: list[dict[str, Any]]) -> tuple[str, dict[str, Any], bool]:
    """Return (plain reading-order text, diagram metadata, looks_like_diagram)."""
    lines = layout_lines(items)
    plain = "\n".join(lines)
    equipment = sorted(set(TAG_RE.findall(plain)))
    line_tags = sorted(set(LINE_RE.findall(plain)))
    equipment = [tag for tag in equipment if tag not in line_tags]
    short_lines = sum(1 for line in lines if len(line) < 60)
    is_diagram = (
        len(equipment) + len(line_tags) >= 2
        or bool(line_tags)
        or (len(lines) >= 4 and short_lines >= 3)
    )
    meta = {
        "line_count": len(lines),
        "equipment_tags": equipment,
        "line_tags": line_tags,
    }
    return plain, meta, is_diagram


def diagram_text(plain: str, meta: dict[str, Any]) -> str:
    """Build the text that will be indexed for a detected process diagram."""
    parts = ["[متن نقشه فرآیند / Diagram OCR — ترتیب بر اساس مختصات]", plain]
    equipment = meta.get("equipment_tags") or []
    line_tags = meta.get("line_tags") or []
    if equipment:
        parts.append("تجهیزات شناسایی شده: " + ", ".join(equipment))
    if line_tags:
        parts.append("شماره خطوط شناسایی شده: " + ", ".join(line_tags))
    return "\n\n".join(part for part in parts if part.strip())
