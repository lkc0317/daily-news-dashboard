"""Minimal local static preview server for web/ + local_data/.

Serves:
  /      -> web/index.html
  /data/ -> local_data/ (latest.json, archive/index.json, archive/YYYY-MM-DD.json)

Usage:
  python scripts/serve_web.py
  # Then open http://127.0.0.1:8080/
"""

from __future__ import annotations

import argparse
import functools
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

REPO_ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = REPO_ROOT / "web"
DATA_DIR = REPO_ROOT / "local_data"


class DigestPreviewHandler(SimpleHTTPRequestHandler):
    def translate_path(self, path: str) -> str:
        clean = unquote(path.split("?", 1)[0].split("#", 1)[0])
        if clean.startswith("/data/"):
            rel = clean[len("/data/") :]
            base = DATA_DIR.resolve()
            target = (base / rel).resolve()
            if target.is_relative_to(base):
                return str(target)
            return str(base / "__blocked__")
        web_base = WEB_DIR.resolve()
        if clean in {"", "/"}:
            return str(web_base / "index.html")
        rel = clean.lstrip("/")
        target = (web_base / rel).resolve()
        if target.is_relative_to(web_base):
            return str(target)
        return str(web_base / "__blocked__")

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


def main() -> int:
    parser = argparse.ArgumentParser(description="Preview web/index.html with local_data/")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()

    handler = functools.partial(DigestPreviewHandler, directory=str(WEB_DIR))
    with ThreadingHTTPServer((args.host, args.port), handler) as server:
        print(f"Serving Personal News Intelligence Hub at http://{args.host}:{args.port}/")
        print(f"Data mount: /data/ -> {DATA_DIR}")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\nStopped.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
