"""A stand-in for Amazon S3 on this computer (tests of the Delta Lake connection's S3 sign-ins, its Browse
lakes and its Delta tables made on S3): no real bucket is ever reached, and every key and value is made up.

It answers what DuckDB's httpfs asks, path style (http://127.0.0.1:<port>/<bucket>/<key>), the way Amazon
documents it:

  GET    /<bucket>?list-type=2&prefix=...&continuation-token=...   ListObjectsV2 (paged: PAGE keys a page)
  HEAD   /<bucket>/<key>                                          an object's size, time and ETag
  GET    /<bucket>/<key>                                          an object (Range requests too)
  PUT    /<bucket>/<key>                                          an object written whole
  POST   /<bucket>/<key>?uploads, PUT ?partNumber&uploadId, POST ?uploadId   a multipart upload

Every request must be signed (AWS Signature Version 4) with the made-up access key id: its Authorization
header's Credential names it (the signature itself is not recomputed here), and temporary keys' session token
rides in X-Amz-Security-Token. What was asked is kept in `requests` (never a secret).
"""

from __future__ import annotations

import hashlib
import threading
import time
from email.utils import formatdate
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit
from xml.sax.saxutils import escape

KEY_ID = "MADEUPACCESSKEY2101"
SECRET_KEY = "made-up-secret-access-key-2102"
SESSION_TOKEN = "made-up-session-token-2103"
BUCKET = "made-up-bucket"
REGION = "us-east-1"
PAGE = 50
NOT_TO_BE_SEEN = (SECRET_KEY, SESSION_TOKEN)


class S3StandIn:
    """Objects under `root/<bucket>/` on disk; `token` set: every request must carry that session token."""

    def __init__(self, root: Path, token: str = "") -> None:
        self.root, self.token = root, token
        self.requests: list[dict[str, Any]] = []
        self.uploads: dict[str, dict[int, bytes]] = {}
        standin = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:
                return

            def _answer(self, status: int, body: bytes = b"", headers: dict[str, str] | None = None) -> None:
                self.send_response(status)
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                if "Content-Length" not in (headers or {}):
                    self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(body)

            def _body(self) -> bytes:
                return self.rfile.read(int(self.headers.get("Content-Length") or 0))

            def _handle(self) -> None:
                data = self._body() if self.command in ("PUT", "POST") else b""
                headers = {k.lower(): v for k, v in self.headers.items()}
                self._answer(*standin.answer(self.command, self.path, headers, data))

            do_GET = do_HEAD = do_PUT = do_POST = do_DELETE = _handle

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.endpoint = f"http://127.0.0.1:{self._server.server_address[1]}"
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    def start(self) -> S3StandIn:
        self._thread.start()
        return self

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()

    def seen(self, method: str) -> list[dict[str, Any]]:
        return [r for r in self.requests if r["method"] == method]

    # ===== the answers =====

    def _signed(self, headers: dict[str, str]) -> bool:
        said = headers.get("authorization", "")
        if not said.startswith("AWS4-HMAC-SHA256 ") or f"Credential={KEY_ID}/" not in said:
            return False
        return not self.token or headers.get("x-amz-security-token") == self.token

    def answer(
        self, method: str, path: str, headers: dict[str, str], data: bytes
    ) -> tuple[int, bytes, dict[str, str]]:
        parts = urlsplit(path)
        query = {k: v[0] for k, v in parse_qs(parts.query, keep_blank_values=True).items()}
        bucket, _, key = unquote(parts.path).lstrip("/").partition("/")
        self.requests.append({"method": method, "bucket": bucket, "key": key, "query": sorted(query)})
        if not self._signed(headers):
            return 403, _error("AccessDenied", "The request was not signed with the made-up key."), {}
        if bucket != BUCKET:
            return 404, _error("NoSuchBucket", "The specified bucket does not exist."), {}
        if not key and method == "GET":
            return self.listing(query)
        file = self.root.joinpath(bucket, *key.split("/"))
        if method in ("GET", "HEAD"):
            return self.read(file, headers)
        if method == "POST" and "uploads" in query:
            upload = hashlib.sha256(f"{key}{time.time_ns()}".encode()).hexdigest()[:16]
            self.uploads[upload] = {}
            body = f"<InitiateMultipartUploadResult><Bucket>{bucket}</Bucket><Key>{escape(key)}</Key>"
            return 200, (body + f"<UploadId>{upload}</UploadId></InitiateMultipartUploadResult>").encode(), {}
        if method == "PUT" and "uploadId" in query:
            self.uploads[query["uploadId"]][int(query["partNumber"])] = data
            return 200, b"", {"ETag": f'"{hashlib.md5(data).hexdigest()}"'}  # noqa: S324 (S3's own ETag)
        if method == "POST" and "uploadId" in query:
            parts_of = self.uploads.pop(query["uploadId"])
            self._write(file, b"".join(parts_of[n] for n in sorted(parts_of)))
            body = f"<CompleteMultipartUploadResult><Key>{escape(key)}</Key></CompleteMultipartUploadResult>"
            return 200, body.encode(), {}
        if method == "PUT":
            self._write(file, data)
            return 200, b"", {"ETag": f'"{hashlib.md5(data).hexdigest()}"'}  # noqa: S324
        return 400, _error("InvalidRequest", f"This stand-in does not take {method} there."), {}

    def _write(self, file: Path, data: bytes) -> None:
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(data)

    def read(self, file: Path, headers: dict[str, str]) -> tuple[int, bytes, dict[str, str]]:
        if not file.is_file():
            return 404, _error("NoSuchKey", "The specified key does not exist."), {}
        data = file.read_bytes()
        meta = {"ETag": f'"{hashlib.md5(data).hexdigest()}"',  # noqa: S324
                "Last-Modified": formatdate(file.stat().st_mtime, usegmt=True),
                "Content-Type": "application/octet-stream", "Accept-Ranges": "bytes"}  # fmt: skip
        wanted = headers.get("range", "")
        if wanted.startswith("bytes="):
            start, _, end = wanted[6:].partition("-")
            first, last = int(start), min(int(end) if end else len(data) - 1, len(data) - 1)
            piece = data[first : last + 1]
            return 206, piece, meta | {"Content-Range": f"bytes {first}-{last}/{len(data)}"}
        return 200, data, meta

    def listing(self, query: dict[str, str]) -> tuple[int, bytes, dict[str, str]]:
        prefix = query.get("prefix", "")
        base = self.root / BUCKET
        keys = sorted(str(f.relative_to(base)).replace("\\", "/") for f in base.rglob("*") if f.is_file())
        keys = [k for k in keys if k.startswith(prefix)]
        after = query.get("continuation-token", "")
        if after:
            keys = [k for k in keys if k > after]
        page, more = keys[:PAGE], len(keys) > PAGE
        items = "".join(
            f"<Contents><Key>{escape(k)}</Key><Size>{(base / k).stat().st_size}</Size>"
            f'<LastModified>2026-12-01T10:00:00.000Z</LastModified><ETag>"e"</ETag></Contents>'
            for k in page
        )
        token = f"<NextContinuationToken>{escape(page[-1])}</NextContinuationToken>" if more else ""
        body = (
            '<?xml version="1.0" encoding="UTF-8"?><ListBucketResult>'
            f"<Name>{BUCKET}</Name><Prefix>{escape(prefix)}</Prefix><KeyCount>{len(page)}</KeyCount>"
            f"<MaxKeys>{PAGE}</MaxKeys><IsTruncated>{'true' if more else 'false'}</IsTruncated>{token}{items}"
            "</ListBucketResult>"
        )
        return 200, body.encode(), {"Content-Type": "application/xml"}


def _error(code: str, message: str) -> bytes:
    return f"<Error><Code>{code}</Code><Message>{escape(message)}</Message></Error>".encode()
