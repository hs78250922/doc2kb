#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if [ -x .venv/bin/python ]; then
  PY=".venv/bin/python"
else
  PY="${PYTHON:-python3}"
fi
"$PY" -m pip install --upgrade pip
"$PY" -m pip install --index-url https://pypi.org/simple 'paddlepaddle<3.3' paddleocr onnxruntime
echo "PaddleOCR installed. Restart the app and check /api/ocr/status."
