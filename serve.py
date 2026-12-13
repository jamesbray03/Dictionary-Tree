"""Serve the web folder to this laptop and to other devices on the same network.

Usage: python serve.py [port]      (needs only Python, no packages)
"""
import mimetypes
import posixpath
import socket
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

WEB = (Path(__file__).resolve().parent / "web").resolve()
TYPES = {".js": "text/javascript", ".json": "application/json", ".woff2": "font/woff2", ".csv": "text/csv",
         ".gz": "application/gzip", ".txt": "text/plain", ".html": "text/html", ".css": "text/css"}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self, body=True):
        path = posixpath.normpath(unquote(urlsplit(self.path).path)).lstrip("/")
        target = (WEB / (path if path not in ("", ".") else "index.html")).resolve()
        if not target.is_relative_to(WEB) or not target.is_file():
            return self.reply(404, b"Not found", {"Content-Type": "text/plain"}, body)
        st = target.stat()
        tag = f'"{st.st_mtime_ns:x}-{st.st_size:x}"'
        head = {"ETag": tag, "Cache-Control": "no-cache"}
        if self.headers.get("If-None-Match") == tag:
            return self.reply(304, b"", head, body)
        kind = TYPES.get(target.suffix) or mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        head["Content-Type"] = kind + ("; charset=utf-8" if kind.startswith("text/") or kind.endswith("json") else "")
        self.reply(200, target.read_bytes(), head, body)

    def do_HEAD(self):
        self.do_GET(body=False)

    def reply(self, code, data, head, body):
        self.send_response(code)
        for k, v in head.items():
            self.send_header(k, v)
        if code != 304:
            self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if body:
            self.wfile.write(data)

    def log_message(self, *args):
        pass


class Server(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows, address reuse would let a second copy silently share the port.
    allow_reuse_address = sys.platform != "win32"

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], ConnectionError):
            super().handle_error(request, client_address)


def lan_address():
    """Address other devices use. Connecting a UDP socket picks the outgoing interface without sending anything."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))
            return s.getsockname()[0]
        except OSError:
            return None


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8080
    try:
        server = Server(("0.0.0.0", port), Handler)
    except OSError:
        sys.exit(f"Port {port} is already in use. Try another, for example: python serve.py {port + 1}")
    ip = lan_address()
    print(f"\n  The Dictionary Tree is running.\n\n  This laptop:    http://localhost:{port}")
    if ip:
        print(f"  Other devices:  http://{ip}:{port}   (same Wi-Fi network)")
    print("\n  Press Ctrl+C to stop.\n", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
