import os
os.environ.setdefault("USE_LOCAL_STORE", "true")

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from app import lambda_handler


class Handler(BaseHTTPRequestHandler):
    def _forward(self):
        parsed = urlparse(self.path)
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length).decode("utf-8") if length > 0 else ""

        event = {
            "httpMethod": self.command,
            "path": parsed.path,
            "body": body,
        }
        res = lambda_handler(event)
        self.send_response(res["statusCode"])
        for k, v in res.get("headers", {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(res["body"].encode("utf-8"))

    def do_GET(self):
        self._forward()

    def do_POST(self):
        self._forward()

    def do_PATCH(self):
        self._forward()

    def do_OPTIONS(self):
        self._forward()


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8000"))
    print(f"Blanket Run local API running on http://localhost:{port}")
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
