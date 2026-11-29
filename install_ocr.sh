#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
PY="${PYTHON:-python3}"
"$PY" -m pip install --upgrade pip
"$PY" -m pip install paddlepaddle paddleocr
echo "PaddleOCR installed. Restart the app and check /api/ocr/status."
