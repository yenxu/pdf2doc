"""A single local page: drop a PDF, press a button, get the result.

Runs in the same process as the conversion and listens on this computer only. The standard
library is enough for one page and one action, so there is no web framework or build step.
"""

from __future__ import annotations

import json
import shutil
import signal
import tempfile
import threading
import time
import uuid
import webbrowser
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote, urlsplit

from pdf2doc.convert import Format, Parser, convert_file
from pdf2doc.errors import ConvertError, describe

_HOST = "127.0.0.1"
_PREFIX = "pdf2doc-app-"
_LEFTOVER_AGE = 24 * 60 * 60


def run(parser: Parser, announce: Callable[[str], None], *, open_browser: bool = True) -> None:
    _stop_on_signals()
    _remove_leftovers(Path(tempfile.gettempdir()))
    # Uploads and results live only as long as the app; the browser saves what is downloaded.
    # Windows refuses to delete a file that is still open somewhere, which is no reason to crash.
    with tempfile.TemporaryDirectory(prefix=_PREFIX, ignore_cleanup_errors=True) as work:
        with create_server(parser, Path(work)) as server:
            url = f"http://{_HOST}:{server.server_port}"
            announce(url)
            if open_browser:
                webbrowser.open(url)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass


def _stop_on_signals() -> None:
    """Closing the terminal window must clean up just like Ctrl+C does."""
    # SIGHUP exists on macOS and Linux, SIGBREAK on Windows.
    names = [n for n in ("SIGINT", "SIGHUP", "SIGBREAK") if hasattr(signal, n)]
    numbers = [getattr(signal, n) for n in names]

    def stop(number: int, frame: object) -> None:
        # The signal can come twice, directly and passed on by uv. The second one would
        # interrupt the deletion of the uploads.
        for n in numbers:
            signal.signal(n, signal.SIG_IGN)
        raise KeyboardInterrupt

    for n in numbers:
        signal.signal(n, stop)


def _remove_leftovers(temp: Path) -> None:
    """Windows may kill the app before it cleans up, and the uploads can be confidential."""
    for folder in temp.glob(f"{_PREFIX}*"):
        # Younger ones may belong to another window that is still open.
        if time.time() - folder.stat().st_mtime > _LEFTOVER_AGE:
            shutil.rmtree(folder, ignore_errors=True)


def create_server(parser: Parser, work: Path) -> ThreadingHTTPServer:
    # Port 0 lets the system pick a free one, so a second window never collides.
    server = ThreadingHTTPServer((_HOST, 0), _Handler)
    server.daemon_threads = True
    server.app = _App(parser, work)  # type: ignore[attr-defined]
    return server


class _App:
    def __init__(self, parser: Parser, work: Path) -> None:
        self._parser = parser
        self._work = work
        self._results: dict[str, Path] = {}
        # The Docling models are shared, and two conversions at once would fight over memory.
        self._lock = threading.Lock()

    def convert(self, name: str, to: str, keep_toc: bool, body: Any, size: int) -> dict[str, Any]:
        # Only the last part: a name from outside must not choose a folder.
        name = Path(name.replace("\\", "/")).name
        if Path(name).suffix.lower() != ".pdf":
            raise ConvertError(f"{name or 'The file'} is not a PDF file.")
        if to not in list(Format):
            raise ConvertError(f"Unknown output format: {to}.")
        if size <= 0:
            raise ConvertError(f"{name} is empty.")

        key = uuid.uuid4().hex
        folder = self._work / key
        out = folder / "out"
        out.mkdir(parents=True)
        source = folder / name
        with source.open("wb") as f:
            _copy(body, f, size)
        with self._lock:
            target, warnings = convert_file(
                source, Format(to), out, self._parser, keep_toc=keep_toc
            )
        if target.suffix == ".html":
            # The page needs its images beside it, and a browser downloads only one file.
            target = Path(shutil.make_archive(str(folder / target.stem), "zip", out))
        self._results[key] = target
        return {"name": target.name, "url": f"/files/{key}", "warnings": warnings}

    def result(self, key: str) -> Path | None:
        return self._results.get(key)


class _Handler(BaseHTTPRequestHandler):
    server_version = "pdf2doc"

    @property
    def app(self) -> _App:
        return self.server.app  # type: ignore[attr-defined, no-any-return]

    def do_GET(self) -> None:
        if not self._is_local():
            return self._json(403, {"error": "Not allowed."})
        path = urlsplit(self.path).path
        if path == "/":
            page = (files("pdf2doc") / "templates" / "app.html").read_bytes()
            return self._send(200, "text/html; charset=utf-8", page)
        result = self.app.result(path.removeprefix("/files/"))
        if result is None:
            return self._json(404, {"error": "Not found."})
        self._send(
            200,
            "application/octet-stream",
            result.read_bytes(),
            {"Content-Disposition": f"attachment; filename*=UTF-8''{quote(result.name)}"},
        )

    def do_POST(self) -> None:
        # After an early answer the unread upload would be taken for the next request.
        self.close_connection = True
        if not self._is_local():
            return self._json(403, {"error": "Not allowed."})
        url = urlsplit(self.path)
        if url.path != "/convert":
            return self._json(404, {"error": "Not found."})
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        name = query.get("name", "")
        try:
            answer = self.app.convert(
                name,
                query.get("to", ""),
                query.get("keep_toc") == "1",
                self.rfile,
                int(self.headers.get("Content-Length") or 0),
            )
        except ConvertError as exc:
            return self._json(400, {"error": describe(exc, name)})
        except Exception as exc:  # the page must show it, and the app must stay up
            return self._json(500, {"error": describe(exc, name)})
        self._json(200, answer)

    def _is_local(self) -> bool:
        """Any website can send requests to this computer, so accept only our own page."""
        own = f"{_HOST}:{self.server.server_port}"  # type: ignore[attr-defined]
        return self.headers.get("Host") == own and self.headers.get("Origin") in (
            None,
            f"http://{own}",
        )

    def _json(self, status: int, data: dict[str, Any]) -> None:
        self._send(status, "application/json", json.dumps(data).encode())

    def _send(
        self, status: int, kind: str, body: bytes, headers: dict[str, str] | None = None
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: Any) -> None:
        """Silent: the page shows what matters."""


def _copy(source: Any, target: Any, size: int) -> None:
    while size > 0 and (chunk := source.read(min(size, 1 << 20))):
        target.write(chunk)
        size -= len(chunk)
