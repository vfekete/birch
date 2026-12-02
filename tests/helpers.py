"""A tiny HTTP server for tests: answers from a dict of path -> handler, records every request."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse


class FakeServer:
    def __init__(self) -> None:
        self.routes = {}  # path -> callable(request dict) -> (status, bytes)
        self.requests = []
        server = self

        class Handler(BaseHTTPRequestHandler):
            def _answer(self, method: str) -> None:
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length) if length else b""
                url = urlparse(self.path)
                request = {"method": method, "path": url.path, "query": parse_qs(url.query),
                           "body": body, "headers": dict(self.headers)}
                server.requests.append(request)
                handler = server.routes.get(url.path)
                status, data = handler(request) if handler else (404, b"not found")
                self.send_response(status)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):  # noqa: N802 (http.server's naming)
                self._answer("GET")

            def do_POST(self):  # noqa: N802
                self._answer("POST")

            def log_message(self, *args):
                pass

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self._server.server_port}"
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()


def json_answer(data: dict, status: int = 200):
    return lambda _request: (status, json.dumps(data).encode("utf-8"))
