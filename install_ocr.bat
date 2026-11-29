@echo off
set "PY=%PYTHON%"
if "%PY%"=="" if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
if "%PY%"=="" set "PY=python"
"%PY%" -m pip install --upgrade pip
"%PY%" -m pip install "paddlepaddle<3.3" paddleocr onnxruntime
echo PaddleOCR installed. Restart the app and check /api/ocr/status.
pause
