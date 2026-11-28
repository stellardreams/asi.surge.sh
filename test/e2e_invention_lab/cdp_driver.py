"""Pure-stdlib HTTP static server and headless Chromium WebSocket CDP driver."""

from __future__ import annotations

import base64
import functools
import hashlib
import http.server
import json
import os
import shutil
import socket
import struct
import subprocess
import tempfile
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

_WS_MAGIC = b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11"

_MIME_TYPES: dict[str, str] = {
    ".html": "text/html; charset=utf-8",
    ".htm": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".mjs": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".ico": "image/x-icon",
    ".wasm": "application/wasm",
    ".txt": "text/plain; charset=utf-8",
}


def discover_chromium_binary() -> Path:
    """Locate a headless-capable Chromium binary, preferring Playwright's headless shell."""
    home = Path.home()
    preferred = (
        home
        / ".cache"
        / "ms-playwright"
        / "chromium_headless_shell-1244"
        / "chrome-headless-shell-linux64"
        / "chrome-headless-shell"
    )
    if preferred.is_file() and os.access(preferred, os.X_OK):
        return preferred

    ms_pw = home / ".cache" / "ms-playwright"
    if ms_pw.is_dir():
        for pattern in (
            "chromium_headless_shell-*/chrome-headless-shell-linux64/chrome-headless-shell",
            "chromium-*/chrome-linux64/chrome",
        ):
            matches = sorted(ms_pw.glob(pattern), reverse=True)
            for candidate in matches:
                if candidate.is_file() and os.access(candidate, os.X_OK):
                    return candidate

    for cmd in ("chromium", "chromium-browser", "google-chrome"):
        found = shutil.which(cmd)
        if found:
            return Path(found)

    snap_chromium = Path("/snap/bin/chromium")
    if snap_chromium.is_file() and os.access(snap_chromium, os.X_OK):
        return snap_chromium

    raise FileNotFoundError(
        "Could not locate a Chromium or chrome-headless-shell binary in Playwright cache or PATH"
    )


class _QuietStaticHandler(http.server.SimpleHTTPRequestHandler):
    """Static file handler with explicit MIME types, request logging, and silent stderr."""

    extensions_map = {
        **http.server.SimpleHTTPRequestHandler.extensions_map,
        **_MIME_TYPES,
    }

    def send_response(self, code: int, message: str | None = None) -> None:
        server = self.server
        if hasattr(server, "record_request"):
            server.record_request(self.command, self.path, code)
        super().send_response(code, message)

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return


class _LoggingHTTPServer(http.server.ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, server_address: tuple[str, int], handler_cls: type[http.server.BaseHTTPRequestHandler]) -> None:
        self._log_lock = threading.Lock()
        self.request_log: list[dict[str, Any]] = []
        super().__init__(server_address, handler_cls)

    def record_request(self, method: str, path: str, status: int) -> None:
        with self._log_lock:
            self.request_log.append({"method": method, "path": path, "status": status})


class LocalStaticServer:
    """Ephemeral 127.0.0.1 HTTP static server context manager."""

    def __init__(self, root_dir: str | os.PathLike[str]) -> None:
        self.root_dir = Path(root_dir).resolve()
        self._server: _LoggingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def port(self) -> int:
        if self._server is None:
            raise RuntimeError("LocalStaticServer is not started")
        return int(self._server.server_address[1])

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    @property
    def requests(self) -> list[dict[str, Any]]:
        if self._server is None:
            return []
        with self._server._log_lock:
            return list(self._server.request_log)

    def start(self) -> LocalStaticServer:
        if self._server is not None:
            return self
        handler = functools.partial(_QuietStaticHandler, directory=str(self.root_dir))
        self._server = _LoggingHTTPServer(("127.0.0.1", 0), handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None

    def __enter__(self) -> LocalStaticServer:
        return self.start()

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.stop()


class StdlibWebSocketClient:
    """Pure-Python stdlib RFC-6455 WebSocket client for CDP."""

    def __init__(self, ws_url: str, timeout: float = 15.0) -> None:
        parsed = urllib.parse.urlsplit(ws_url)
        if parsed.scheme != "ws":
            raise ValueError(f"Unsupported WebSocket URL scheme: {ws_url!r}")
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or 80
        path = parsed.path or "/"
        if parsed.query:
            path = f"{path}?{parsed.query}"

        self._sock = socket.create_connection((host, port), timeout=timeout)
        self._sock.settimeout(timeout)
        self._buf = bytearray()
        self._closed = False
        self._handshake(host, port, path)

    def _handshake(self, host: str, port: int, path: str) -> None:
        nonce = base64.b64encode(os.urandom(16)).decode("ascii")
        req = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host}:{port}\r\n"
            f"Upgrade: websocket\r\n"
            f"Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {nonce}\r\n"
            f"Sec-WebSocket-Version: 13\r\n"
            f"\r\n"
        ).encode("ascii")
        self._sock.sendall(req)

        raw = bytearray()
        while b"\r\n\r\n" not in raw:
            chunk = self._sock.recv(4096)
            if not chunk:
                raise ConnectionError("WebSocket handshake failed: EOF before headers")
            raw.extend(chunk)
            if len(raw) > 65536:
                raise ConnectionError("WebSocket handshake response headers too large")

        header_end = raw.index(b"\r\n\r\n") + 4
        header_bytes = bytes(raw[:header_end])
        if header_end < len(raw):
            self._buf.extend(raw[header_end:])

        if not header_bytes.startswith(b"HTTP/1.1 101 "):
            raise ConnectionError(
                f"Unexpected WebSocket handshake status: {header_bytes.splitlines()[0]!r}"
            )

        expected_accept = base64.b64encode(
            hashlib.sha1(nonce.encode("ascii") + _WS_MAGIC).digest()
        ).decode("ascii")
        headers_text = header_bytes.decode("latin-1")
        accept_val = None
        for line in headers_text.splitlines()[1:]:
            if ":" in line:
                k, v = line.split(":", 1)
                if k.strip().lower() == "sec-websocket-accept":
                    accept_val = v.strip()
                    break
        if accept_val != expected_accept:
            raise ConnectionError(
                f"Invalid Sec-WebSocket-Accept: expected {expected_accept!r}, got {accept_val!r}"
            )

    def _recv_exact(self, n: int, timeout: float | None = None) -> bytes:
        if timeout is not None:
            self._sock.settimeout(timeout)
        while len(self._buf) < n:
            chunk = self._sock.recv(max(4096, n - len(self._buf)))
            if not chunk:
                raise ConnectionError("WebSocket connection closed unexpectedly")
            self._buf.extend(chunk)
        out = bytes(self._buf[:n])
        del self._buf[:n]
        return out

    def _send_frame(self, opcode: int, payload: bytes) -> None:
        if self._closed:
            raise ConnectionError("WebSocket is already closed")
        header = bytearray()
        header.append(0x80 | (opcode & 0x0F))
        length = len(payload)
        if length < 126:
            header.append(0x80 | length)
        elif length < 65536:
            header.append(0x80 | 126)
            header.extend(struct.pack("!H", length))
        else:
            header.append(0x80 | 127)
            header.extend(struct.pack("!Q", length))
        mask = os.urandom(4)
        header.extend(mask)
        masked_payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self._sock.sendall(bytes(header) + masked_payload)

    def send_text(self, text: str) -> None:
        self._send_frame(0x1, text.encode("utf-8"))

    def _read_single_frame(self, timeout: float | None = None) -> tuple[bool, int, bytes]:
        b1, b2 = self._recv_exact(2, timeout=timeout)
        fin = (b1 & 0x80) != 0
        opcode = b1 & 0x0F
        masked = (b2 & 0x80) != 0
        length = b2 & 0x7F

        if length == 126:
            (length,) = struct.unpack("!H", self._recv_exact(2, timeout=timeout))
        elif length == 127:
            (length,) = struct.unpack("!Q", self._recv_exact(8, timeout=timeout))

        mask_key = self._recv_exact(4, timeout=timeout) if masked else b""
        payload = self._recv_exact(length, timeout=timeout) if length else b""
        if masked:
            payload = bytes(b ^ mask_key[i % 4] for i, b in enumerate(payload))
        return fin, opcode, payload

    def recv_frame(self, timeout: float | None = None) -> tuple[int, bytes]:
        fin, opcode, payload = self._read_single_frame(timeout=timeout)
        if fin:
            return opcode, payload

        chunks = [payload]
        while True:
            nfin, nopcode, npayload = self._read_single_frame(timeout=timeout)
            if nopcode == 0x8:  # Interleaved Close
                return 0x8, npayload
            if nopcode == 0x9:  # Interleaved Ping -> reply Pong and continue reassembly
                self._send_frame(0xA, npayload)
                continue
            if nopcode == 0xA:  # Interleaved Pong -> ignore and continue reassembly
                continue
            if nopcode != 0x0:
                raise ConnectionError(
                    f"Unexpected WebSocket opcode {nopcode:#x} during fragmented message"
                )
            chunks.append(npayload)
            if nfin:
                break
        return opcode, b"".join(chunks)

    def recv_text(self, timeout: float | None = None) -> str:
        while True:
            opcode, payload = self.recv_frame(timeout=timeout)
            if opcode == 0x9:  # Ping
                self._send_frame(0xA, payload)
                continue
            if opcode == 0xA:  # Pong
                continue
            if opcode == 0x8:  # Close
                self._closed = True
                raise ConnectionError("WebSocket closed by remote peer")
            if opcode in (0x1, 0x0):
                return payload.decode("utf-8")

    def close(self) -> None:
        if not self._closed:
            try:
                self._send_frame(0x8, b"")
            except OSError:
                pass
            self._closed = True
        try:
            self._sock.close()
        except OSError:
            pass


class HeadlessCDPSession:
    """Headless Chromium CDP session capturing console, exceptions, network, and downloads."""

    def __init__(
        self,
        download_dir: str | os.PathLike[str] | None = None,
        viewport: tuple[int, int] = (1440, 900),
    ) -> None:
        self.download_dir = Path(download_dir).resolve() if download_dir else None
        self.viewport = viewport
        self._user_data_dir: tempfile.TemporaryDirectory[str] | None = None
        self._proc: subprocess.Popen[bytes] | None = None
        self._ws: StdlibWebSocketClient | None = None
        self._msg_id = 0
        self._devtools_port: int | None = None

        self.console_errors: list[dict[str, Any]] = []
        self.console_messages: list[dict[str, Any]] = []
        self.page_exceptions: list[dict[str, Any]] = []
        self.network_requests: list[dict[str, Any]] = []
        self.failed_requests: list[dict[str, Any]] = []
        self.http_error_responses: list[dict[str, Any]] = []
        self.download_events: list[dict[str, Any]] = []

    def __enter__(self) -> HeadlessCDPSession:
        chromium_bin = discover_chromium_binary()
        self._user_data_dir = tempfile.TemporaryDirectory(prefix="invention_lab_cdp_")
        if self.download_dir is not None:
            self.download_dir.mkdir(parents=True, exist_ok=True)

        w, h = self.viewport
        cmd = [
            str(chromium_bin),
            "--headless",
            "--no-sandbox",
            "--disable-gpu",
            "--remote-allow-origins=*",
            "--remote-debugging-port=0",
            f"--user-data-dir={self._user_data_dir.name}",
            f"--window-size={w},{h}",
            "--no-first-run",
            "--no-default-browser-check",
            "about:blank",
        ]
        self._proc = subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )

        port = self._wait_for_devtools_port(timeout=15.0)
        self._devtools_port = port
        ws_url = self._discover_page_ws_url(port, timeout=15.0)
        self._ws = StdlibWebSocketClient(ws_url, timeout=15.0)

        self._send_cdp("Page.enable")
        self._send_cdp("Runtime.enable")
        self._send_cdp("Log.enable")
        self._send_cdp("Network.enable")
        self.set_viewport(w, h)

        if self.download_dir is not None:
            try:
                self._send_cdp(
                    "Page.setDownloadBehavior",
                    {
                        "behavior": "allow",
                        "downloadPath": str(self.download_dir),
                        "eventsEnabled": True,
                    },
                )
            except RuntimeError:
                self._send_cdp(
                    "Browser.setDownloadBehavior",
                    {
                        "behavior": "allow",
                        "downloadPath": str(self.download_dir),
                        "eventsEnabled": True,
                    },
                )
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        if self._ws is not None:
            self._ws.close()
            self._ws = None
        if self._proc is not None:
            if self._proc.poll() is None:
                self._proc.terminate()
                try:
                    self._proc.wait(timeout=5.0)
                except subprocess.TimeoutExpired:
                    self._proc.kill()
                    self._proc.wait(timeout=5.0)
            if self._proc.stderr is not None:
                self._proc.stderr.close()
            self._proc = None
        if self._user_data_dir is not None:
            self._user_data_dir.cleanup()
            self._user_data_dir = None

    def _wait_for_devtools_port(self, timeout: float) -> int:
        assert self._user_data_dir is not None
        assert self._proc is not None
        port_file = Path(self._user_data_dir.name) / "DevToolsActivePort"
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self._proc.poll() is not None:
                stderr_out = (
                    self._proc.stderr.read().decode("utf-8", errors="replace")
                    if self._proc.stderr
                    else ""
                )
                raise RuntimeError(
                    f"Chromium exited prematurely ({self._proc.returncode}): {stderr_out}"
                )
            if port_file.is_file():
                content = port_file.read_text(encoding="utf-8", errors="replace").strip()
                first_line = content.splitlines()[0] if content else ""
                if first_line.isdigit():
                    return int(first_line)
            time.sleep(0.05)
        raise TimeoutError("Timed out waiting for Chromium DevToolsActivePort")

    @staticmethod
    def _discover_page_ws_url(port: int, timeout: float) -> str:
        deadline = time.monotonic() + timeout
        list_url = f"http://127.0.0.1:{port}/json/list"
        while time.monotonic() < deadline:
            try:
                with urllib.request.urlopen(list_url, timeout=2.0) as resp:
                    targets = json.loads(resp.read().decode("utf-8"))
                for target in targets:
                    if target.get("type") == "page" and target.get("webSocketDebuggerUrl"):
                        return str(target["webSocketDebuggerUrl"])
            except OSError:
                pass
            time.sleep(0.05)
        raise TimeoutError(f"Timed out waiting for CDP page target on port {port}")

    def _handle_event(self, msg: dict[str, Any]) -> None:
        method = msg.get("method")
        params = msg.get("params", {})
        if method == "Runtime.consoleAPICalled":
            msg_type = params.get("type", "log")
            args = params.get("args", [])
            text_parts = [
                str(a.get("value", a.get("description", "")))
                for a in args
                if isinstance(a, dict)
            ]
            entry = {"type": msg_type, "text": " ".join(text_parts), "raw": params}
            self.console_messages.append(entry)
            if msg_type == "error":
                self.console_errors.append(entry)
        elif method == "Log.entryAdded":
            log_entry = params.get("entry", {})
            if log_entry.get("level") == "error":
                self.console_errors.append(
                    {
                        "type": "log.error",
                        "text": str(log_entry.get("text", "")),
                        "raw": log_entry,
                    }
                )
        elif method == "Runtime.exceptionThrown":
            self.page_exceptions.append(params)
        elif method == "Network.requestWillBeSent":
            req = params.get("request", {})
            self.network_requests.append(
                {
                    "requestId": params.get("requestId"),
                    "url": req.get("url", ""),
                    "method": req.get("method", "GET"),
                    "resourceType": params.get("type", "Other"),
                }
            )
        elif method == "Network.loadingFailed":
            self.failed_requests.append(params)
        elif method == "Network.responseReceived":
            resp = params.get("response", {})
            status = int(resp.get("status", 0))
            if status >= 400:
                self.http_error_responses.append(
                    {
                        "url": resp.get("url", ""),
                        "status": status,
                        "statusText": resp.get("statusText", ""),
                    }
                )
        elif method in ("Page.downloadWillBegin", "Page.downloadProgress", "Browser.downloadWillBegin", "Browser.downloadProgress"):
            self.download_events.append({"method": method, "params": params})

    def _send_cdp(
        self,
        method: str,
        params: dict[str, Any] | None = None,
        timeout: float = 15.0,
    ) -> dict[str, Any]:
        if self._ws is None:
            raise RuntimeError("HeadlessCDPSession is not active")
        self._msg_id += 1
        target_id = self._msg_id
        payload = json.dumps({"id": target_id, "method": method, "params": params or {}})
        self._ws.send_text(payload)

        deadline = time.monotonic() + timeout
        while True:
            remaining = max(0.05, deadline - time.monotonic())
            if time.monotonic() >= deadline:
                raise TimeoutError(f"CDP command {method} timed out after {timeout}s")
            raw = self._ws.recv_text(timeout=remaining)
            msg = json.loads(raw)
            if "id" in msg and msg["id"] == target_id:
                if "error" in msg:
                    raise RuntimeError(f"CDP error in {method}: {msg['error']}")
                return msg.get("result", {})
            if "method" in msg:
                self._handle_event(msg)

    def drain_events(self, duration_s: float = 0.2) -> None:
        if self._ws is None:
            return
        deadline = time.monotonic() + duration_s
        while time.monotonic() < deadline:
            remaining = max(0.01, min(0.05, deadline - time.monotonic()))
            try:
                raw = self._ws.recv_text(timeout=remaining)
            except (TimeoutError, socket.timeout):
                continue
            msg = json.loads(raw)
            if "method" in msg:
                self._handle_event(msg)

    def navigate(self, url: str, wait_idle_s: float = 1.0) -> None:
        self._send_cdp("Page.navigate", {"url": url})
        self.wait_for("document.readyState === 'complete'", timeout=15.0)
        if wait_idle_s > 0:
            self.drain_events(wait_idle_s)

    def eval_js(
        self,
        expression: str,
        await_promise: bool = True,
        timeout: float = 15.0,
    ) -> Any:
        result = self._send_cdp(
            "Runtime.evaluate",
            {
                "expression": expression,
                "returnByValue": True,
                "awaitPromise": await_promise,
            },
            timeout=timeout,
        )
        if "exceptionDetails" in result:
            details = result["exceptionDetails"]
            raise RuntimeError(f"JS exception during eval_js: {details}")
        remote = result.get("result", {})
        return remote.get("value")

    def wait_for(
        self,
        predicate_js: str,
        timeout: float = 15.0,
        poll_interval: float = 0.1,
    ) -> Any:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.drain_events(0.02)
            val = self.eval_js(f"Boolean({predicate_js})", await_promise=True)
            if val:
                return val
            time.sleep(poll_interval)
        raise TimeoutError(f"Timed out after {timeout}s waiting for JS predicate: {predicate_js}")

    def set_viewport(self, w: int, h: int, mobile: bool | None = None) -> None:
        self.viewport = (w, h)
        is_mobile = (w < 768) if mobile is None else mobile
        self._send_cdp(
            "Emulation.setDeviceMetricsOverride",
            {
                "width": int(w),
                "height": int(h),
                "deviceScaleFactor": 1,
                "mobile": is_mobile,
            },
        )

    def wait_for_download(
        self,
        filename_substr: str = "genome",
        timeout: float = 10.0,
    ) -> Path:
        if self.download_dir is None:
            raise RuntimeError("HeadlessCDPSession was created without download_dir")
        needle = filename_substr.lower()
        deadline = time.monotonic() + timeout
        last_sizes: dict[Path, int] = {}
        while time.monotonic() < deadline:
            self.drain_events(0.05)
            for candidate in sorted(self.download_dir.iterdir()):
                if not candidate.is_file():
                    continue
                name_lower = candidate.name.lower()
                if name_lower.endswith(".crdownload") or name_lower.endswith(".tmp"):
                    continue
                if needle not in name_lower:
                    continue
                size = candidate.stat().st_size
                if size > 0 and last_sizes.get(candidate) == size:
                    return candidate
                last_sizes[candidate] = size
            time.sleep(0.05)
        existing = [p.name for p in self.download_dir.iterdir()]
        raise TimeoutError(
            f"Timed out waiting for download matching {filename_substr!r} in {self.download_dir}; "
            f"found={existing}"
        )

    def assert_zero_external_requests(self, allowed_host: str = "127.0.0.1") -> None:
        self.drain_events(0.1)
        external: list[str] = []
        for req in self.network_requests:
            url = str(req.get("url", ""))
            if not url or url.startswith(("blob:", "data:", "about:")):
                continue
            parsed = urllib.parse.urlsplit(url)
            if parsed.hostname != allowed_host:
                external.append(url)
        if external:
            raise AssertionError(f"External network requests detected: {external}")

    def assert_clean_runtime(self) -> None:
        self.drain_events(0.15)
        problems: list[str] = []
        if self.console_errors:
            problems.append(f"console_errors={self.console_errors}")
        if self.page_exceptions:
            problems.append(f"page_exceptions={self.page_exceptions}")
        if self.failed_requests:
            problems.append(f"failed_requests={self.failed_requests}")
        if self.http_error_responses:
            problems.append(f"http_error_responses={self.http_error_responses}")
        if problems:
            raise AssertionError("Runtime errors observed in headless browser: " + "; ".join(problems))
