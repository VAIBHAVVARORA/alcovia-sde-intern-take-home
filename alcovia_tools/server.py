"""Stdlib HTTP server. `python3 -m alcovia_tools` (env: PORT, DATA_DIR, ACTIONS_LOG)."""
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .errors import HTTP_STATUS, INVALID, NOT_FOUND
from .registry import describe_tools, dispatch
from .store import Store

ROOT = Path(__file__).resolve().parent.parent


def make_store() -> Store:
    return Store(os.environ.get("DATA_DIR", ROOT / "data"),
                 os.environ.get("ACTIONS_LOG", ROOT / "actions_log.jsonl"))


def make_handler(store: Store):
    class Handler(BaseHTTPRequestHandler):
        def _send(self, status: int, payload):
            raw = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _error(self, code, message):
            self._send(HTTP_STATUS[code], {"ok": False, "error": {"code": code, "message": message}})

        def do_GET(self):
            if self.path.rstrip("/") == "/tools":
                self._send(200, describe_tools())
            else:
                self._error(NOT_FOUND, "Unknown path.")

        def do_POST(self):
            path = self.path.split("?")[0].rstrip("/")
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b""
            if path == "/reset":
                store.reset()
                return self._send(200, {"ok": True, "data": {"reset": True}})
            if not path.startswith("/tools/"):
                return self._error(NOT_FOUND, "Unknown path.")
            try:
                body = json.loads(raw or b"{}")
            except ValueError:
                return self._error(INVALID, "Request body is not valid JSON.")
            result = dispatch(store, path[len("/tools/"):], body)
            status = 200 if result["ok"] else HTTP_STATUS[result["error"]["code"]]
            self._send(status, result)

        def log_message(self, *_):  # keep stdout quiet
            pass

    return Handler


def main():
    port = int(os.environ.get("PORT", "8000"))
    server = ThreadingHTTPServer(("0.0.0.0", port), make_handler(make_store()))
    print(f"Alcovia tools listening on :{port}")
    server.serve_forever()
