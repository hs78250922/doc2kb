@echo off
set "PY=%PYTHON%"
if "%PY%"=="" set "PY=python"
"%PY%" -m pip install --upgrade pip
"%PY%" -m pip install paddlepaddle paddleocr
echo PaddleOCR installed. Restart the app and check /api/ocr/status.
pause
