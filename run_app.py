"""Entry point for the packaged Windows executable (PyInstaller).

Starts the doc2kb service on loopback, opens the browser, and stores data
next to the executable. Run ``doc2kb.exe`` and stop it with Ctrl+C or by
closing the console window.
"""

from __future__ import annotations

import os
import threading
import webbrowser

import uvicorn

from app import config
from app.main import app


def main() -> None:
    config.ensure_dirs()
    host = os.getenv("DOC2KB_HOST", "127.0.0.1")
    port = config.PORT
    url = f"http://127.0.0.1:{port}"
    print(f"doc2kb  ->  {url}   (data: {config.DATA_DIR})")
    print("Stop with Ctrl+C or close this window.")
    if host == "127.0.0.1":
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    uvicorn.run(app, host=host, port=port, log_level="info")


if __name__ == "__main__":
    main()
