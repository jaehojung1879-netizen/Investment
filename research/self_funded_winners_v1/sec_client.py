"""Rate-limited, caching SEC downloader.

`serve` holds the operator's SEC contact string (environment variable SEC_USER_AGENT) in ONE process and
hands other scripts cached file paths, so the contact never enters a file, a log or a command line.
All requests share one limiter (at most 8 per second, brief section 3.4). Nothing here logs headers.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import os
import sys
import threading
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PORT = int(os.environ.get("SFW_SEC_PORT", "8765"))
MAX_PER_SECOND = 8.0
ALLOWED_HOSTS = {"www.sec.gov", "data.sec.gov"}


def cache_dir() -> Path:
    root = Path(os.environ["SFW_CACHE"])
    root.mkdir(parents=True, exist_ok=True)
    return root


def cache_path(url: str) -> Path:
    digest = hashlib.sha256(url.encode()).hexdigest()
    return cache_dir() / "http" / digest[:2] / (digest + ".gz")


class Limiter:
    def __init__(self, rate: float):
        self.gap, self.next, self.lock = 1.0 / rate, 0.0, threading.Lock()

    def wait(self) -> None:
        with self.lock:
            now = time.monotonic()
            slot = max(now, self.next)
            self.next = slot + self.gap
        time.sleep(max(0.0, slot - now))


LIMITER = Limiter(MAX_PER_SECOND * 0.95)


def _download(url: str, max_bytes: int | None) -> tuple[int, bytes]:
    import requests

    session = _LOCAL.__dict__.setdefault("session", requests.Session())
    headers = {"User-Agent": os.environ["SEC_USER_AGENT"], "Accept-Encoding": "gzip, deflate"}
    if max_bytes:
        headers["Range"] = f"bytes=0-{max_bytes - 1}"
    status = 0
    for attempt in range(3):
        LIMITER.wait()
        try:
            response = session.get(url, headers=headers, timeout=(15, 60))
            status, body = response.status_code, response.content
        except requests.RequestException:
            time.sleep(2 * (attempt + 1))
            continue
        if status in (200, 206, 403, 404):  # a refusal is an answer: never hammer it
            return status, body
        time.sleep(3 * (attempt + 1))
    return status, b""


_LOCAL = threading.local()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # never log a request line
        return

    def do_GET(self):
        query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        url = query["url"][0]
        cap = int(query.get("cap", ["0"])[0]) or None
        if urllib.parse.urlparse(url).hostname not in ALLOWED_HOSTS:
            return self._reply(400, {"error": "HOST_NOT_ALLOWED"})
        path = cache_path(url if not cap else f"{url}#0-{cap}")
        if not path.exists():
            status, body = _download(url, cap)
            if status not in (200, 206):
                return self._reply(200, {"status": status, "path": None, "refusal": body[:6000].decode("utf8", "replace")})
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(f".{threading.get_ident()}.tmp")
            tmp.write_bytes(gzip.compress(body, 3))
            tmp.replace(path)
        return self._reply(200, {"status": 200, "path": str(path)})

    def _reply(self, code: int, payload: dict):
        body = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def fetch(url: str, cap: int | None = None) -> bytes | None:
    """Return the bytes of a SEC url through the local server (None when SEC does not serve it)."""
    path = cache_path(url if not cap else f"{url}#0-{cap}")
    if not path.exists():
        query = urllib.parse.urlencode({"url": url, **({"cap": cap} if cap else {})})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(f"http://127.0.0.1:{PORT}/?{query}", timeout=1200) as reply:
            if json.load(reply).get("path") is None:
                return None
    return gzip.decompress(path.read_bytes())


if __name__ == "__main__":
    if not os.environ.get("SEC_USER_AGENT"):
        sys.exit("SEC_USER_AGENT is not set: export a contact string for SEC and start again.")
    if sys.argv[1:] == ["serve"]:
        cache_dir()
        ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
