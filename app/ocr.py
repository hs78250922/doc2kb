"""Local PaddleOCR adapter with support for both PaddleOCR 2.x and 3.x APIs."""

from __future__ import annotations

import os
import platform
import sys
import threading
from pathlib import Path
from typing import Any

from . import config

# Pre-built PaddlePaddle wheels crash with SIGSEGV on Linux ARM64. Route
# inference through ONNX Runtime there (PaddleOCR 3.x supports it natively).
_IS_AARCH64 = sys.platform.startswith("linux") and platform.machine().lower() in (
    "aarch64",
    "arm64",
)
if _IS_AARCH64:
    os.environ.setdefault("FLAGS_enable_pir_in_executor", "0")
    os.environ.setdefault("FLAGS_enable_pir_api", "0")
    os.environ.setdefault("FLAGS_use_mkldnn", "false")

_engine: Any = None
_engine_lang: str | None = None
_last_error: str | None = None
_lock = threading.RLock()

INSTALL_HINT = (
    "OCR محلی نیاز به PaddleOCR دارد: "
    "python -m pip install paddlepaddle paddleocr onnxruntime  "
    "(ویندوز: install_ocr.bat، لینوکس: ./install_ocr.sh). "
    "روی Linux ARM64 مسیر ONNX Runtime بهطور خودکار انتخاب میشود."
)


def status() -> dict[str, Any]:
    try:
        import paddleocr  # noqa: F401
    except Exception as exc:  # noqa: BLE001
        return {
            "available": False,
            "installed": False,
            "language": config.OCR_LANG,
            "loaded_lang": None,
            "error": str(exc),
            "hint": INSTALL_HINT,
        }
    return {
        "available": True,
        "installed": True,
        "language": config.OCR_LANG,
        "loaded_lang": _engine_lang,
        "loaded": _engine is not None,
        "engine": "onnxruntime" if _IS_AARCH64 else "paddle",
        "min_confidence": config.OCR_MIN_CONF,
        "last_error": _last_error,
    }


def _new_engine(lang: str) -> Any:
    import paddleocr  # type: ignore

    base: dict[str, Any] = dict(lang=lang)
    if _IS_AARCH64:
        # PaddleOCR 3.x accepts these; 2.x will raise TypeError and fall back.
        base.update(engine="onnxruntime", enable_hpi=False)
    attempts = (
        dict(
            base,
            use_doc_orientation_classify=False,
            use_doc_unwarping=False,
            use_textline_orientation=False,
        ),
        dict(base, use_angle_cls=True),
        dict(base),
    )
    last: Exception | None = None
    for kwargs in attempts:
        try:
            return paddleocr.PaddleOCR(**kwargs)
        except TypeError as exc:  # API version mismatch, try the next signature
            last = exc
            continue
        except Exception as exc:  # noqa: BLE001 - model download/init problem
            last = exc
            break
    raise RuntimeError(f"PaddleOCR init failed for lang={lang}: {last}")


def get_engine() -> Any:
    global _engine, _engine_lang, _last_error
    with _lock:
        if _engine is not None:
            return _engine
        if _last_error:
            raise RuntimeError(_last_error)
        languages = []
        for lang in (config.OCR_LANG, "en"):
            if lang and lang not in languages:
                languages.append(lang)
        errors = []
        for lang in languages:
            try:
                _engine = _new_engine(lang)
                _engine_lang = lang
                return _engine
            except Exception as exc:  # noqa: BLE001
                errors.append(str(exc))
        _last_error = " | ".join(errors) or INSTALL_HINT
        raise RuntimeError(_last_error)


def _line_from(node: Any) -> tuple[Any, str, float] | None:
    if not isinstance(node, (list, tuple)) or len(node) < 2:
        return None
    poly, info = node[0], node[1]
    if (
        isinstance(info, (list, tuple))
        and len(info) >= 2
        and isinstance(info[0], str)
        and isinstance(info[1], (int, float))
    ):
        return poly, info[0], float(info[1])
    return None


def _flatten_legacy(result: Any) -> list[tuple[Any, str, float]]:
    out: list[tuple[Any, str, float]] = []

    def walk(node: Any) -> None:
        line = _line_from(node)
        if line is not None:
            out.append(line)
            return
        if isinstance(node, (list, tuple)):
            for child in node:
                walk(child)

    walk(result)
    return out


def _flatten_predict(result: Any) -> list[tuple[Any, str, float]]:
    out: list[tuple[Any, str, float]] = []
    pages = result if isinstance(result, (list, tuple)) else [result]
    for page in pages:
        if isinstance(page, dict):
            texts = page.get("rec_texts") or []
            scores = page.get("rec_scores") or []
            polys = page.get("rec_polys") or page.get("dt_polys") or []
            for i, text in enumerate(texts):
                poly = polys[i] if i < len(polys) else None
                score = scores[i] if i < len(scores) else 1.0
                out.append((poly, str(text), float(score)))
        else:
            out.extend(_flatten_legacy(page))
    return out


def _raw_items(engine: Any, array: Any) -> list[tuple[Any, str, float]]:
    if hasattr(engine, "predict"):
        try:
            return _flatten_predict(engine.predict(array))
        except TypeError:
            pass
    if hasattr(engine, "ocr"):
        try:
            return _flatten_legacy(engine.ocr(array, cls=True))
        except TypeError:
            return _flatten_legacy(engine.ocr(array))
    raise RuntimeError("PaddleOCR instance has neither predict() nor ocr()")


def _coords(poly: Any) -> tuple[float, float, float]:
    if poly is None:
        return 0.0, 0.0, 12.0
    try:
        import numpy as np  # type: ignore

        points = np.asarray(poly, dtype=float).reshape(-1, 2)
        x = float(points[:, 0].min())
        y = float(points[:, 1].min())
        h = float(points[:, 1].max() - y)
        return x, y, max(8.0, h)
    except Exception:  # noqa: BLE001
        return 0.0, 0.0, 12.0


def ocr_array(array: Any) -> list[dict[str, Any]]:
    """OCR a numpy RGB array and return positioned text items."""
    items: list[dict[str, Any]] = []
    for poly, text, conf in _raw_items(get_engine(), array):
        text = (text or "").strip()
        if not text or conf < config.OCR_MIN_CONF:
            continue
        x, y, h = _coords(poly)
        items.append({"text": text, "conf": round(conf, 3), "x": x, "y": y, "h": h})
    items.sort(key=lambda item: (item["y"], item["x"]))
    return items


def ocr_pil(image: Any) -> list[dict[str, Any]]:
    """OCR a PIL image (EXIF-corrected and downscaled when very large)."""
    from PIL import Image, ImageOps  # imported lazily so --help/health stays light
    import numpy as np  # type: ignore

    img = ImageOps.exif_transpose(image).convert("RGB")
    width, height = img.size
    scale = min(1.0, config.OCR_MAX_SIDE / max(width, height))
    if scale < 1.0:
        img = img.resize((max(1, int(width * scale)), max(1, int(height * scale))))
    return ocr_array(np.asarray(img))


def ocr_image_file(path: str | Path) -> list[list[dict[str, Any]]]:
    """OCR every frame of an image (multi-page TIFF supported)."""
    from PIL import Image  # imported lazily

    frames = []
    with Image.open(path) as image:
        for index in range(getattr(image, "n_frames", 1)):
            image.seek(index)
            frames.append(image.copy())
    return [ocr_pil(frame) for frame in frames]
