"""Mouth Exit Plug — read-only external output gateway.

This service is deliberately separate from the existing entry Plug.  It does
not accept composition requests, inspect the Composer Master, write Composer
files, or provide genre/audio/instrument routes.  It only relays the two
read-only routes currently consumed by Sandbox Output:

* GET/HEAD /jobs/<32-hex-id>
* GET/HEAD /sandbox-output/sandbox-tracks-<32-hex-id>.zip

The browser remains responsible for the explicit export/save action.  This
gateway has no server-side save, overwrite, or delete operation.
"""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import re
import threading
import urllib.error
import urllib.request
from urllib.parse import urlsplit


HOST = os.environ.get("HOST", "0.0.0.0")
PORT = int(os.environ.get("PORT", "10000"))
INTERFACE = "COMPOSER_INTERFACE_V1"
UPSTREAM = os.environ.get("COMPOSER_URL", "").strip().rstrip("/")
TIMEOUT = float(os.environ.get("COMPOSER_TIMEOUT_SECONDS", "60"))
MAX_OUTPUT_BYTES = int(os.environ.get("EXIT_MAX_OUTPUT_BYTES", str(512 * 1024 * 1024)))

JOB_ROUTE = re.compile(r"^/jobs/[0-9a-f]{32}$")
ZIP_ROUTE = re.compile(r"^/sandbox-output/sandbox-tracks-[0-9a-f]{32}\.zip$")


def upstream_url(path):
    if not UPSTREAM:
        raise RuntimeError("COMPOSER_URL_NOT_CONFIGURED")
    return UPSTREAM + path


def upstream_is_ready(http_status, state):
    """Accept only the preserved Composer readiness responses."""
    return (
        http_status == 200
        and isinstance(state, dict)
        and (
            state.get("status") == "BRIDGE_READY"
            or (
                state.get("status") == "COMPOSER_READY"
                and state.get("outbound_ready") is True
            )
        )
    )


def allowed_output_path(path):
    return JOB_ROUTE.fullmatch(path) or ZIP_ROUTE.fullmatch(path)


class Handler(BaseHTTPRequestHandler):
    """Read-only output boundary; no composition-entry methods are exposed."""

    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, HEAD, OPTIONS")
        self.send_header(
            "Access-Control-Expose-Headers",
            "Content-Disposition, Content-Length, Content-Range, Accept-Ranges",
        )
        self.send_header("Cache-Control", "no-store")

    def _json(self, code, payload, extra_headers=None):
        body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        if extra_headers:
            for key, value in extra_headers.items():
                self.send_header(key, value)
        self._cors()
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _method_not_allowed(self):
        return self._json(
            405,
            {
                "status": "METHOD_NOT_ALLOWED",
                "role": "MOUTH_EXIT_PLUG",
                "allowed": ["GET", "HEAD", "OPTIONS"],
            },
            {"Allow": "GET, HEAD, OPTIONS"},
        )

    def _proxy(self, method, path):
        request = urllib.request.Request(upstream_url(path), method=method)
        try:
            response = urllib.request.urlopen(request, timeout=TIMEOUT)
        except urllib.error.HTTPError as exc:
            response = exc

        is_archive = bool(ZIP_ROUTE.fullmatch(path))
        advertised_length = response.headers.get("Content-Length")
        if is_archive and advertised_length:
            try:
                if int(advertised_length) > MAX_OUTPUT_BYTES:
                    response.close()
                    return self._json(
                        413,
                        {
                            "status": "OUTPUT_TOO_LARGE",
                            "max_bytes": MAX_OUTPUT_BYTES,
                        },
                    )
            except ValueError:
                pass

        if method == "HEAD" or not is_archive:
            body = b"" if method == "HEAD" else response.read()
            if not response.headers.get("Content-Length"):
                content_length = str(len(body))
            else:
                content_length = response.headers.get("Content-Length")
            self.send_response(response.status)
            for key in (
                "Content-Type",
                "Content-Range",
                "Accept-Ranges",
                "Content-Disposition",
                "ETag",
            ):
                value = response.headers.get(key)
                if value:
                    self.send_header(key, value)
            if content_length:
                self.send_header("Content-Length", content_length)
            self._cors()
            self.end_headers()
            if method != "HEAD" and body:
                self.wfile.write(body)
            response.close()
            return

        self.send_response(response.status)
        for key in (
            "Content-Type",
            "Content-Length",
            "Content-Range",
            "Accept-Ranges",
            "Content-Disposition",
            "ETag",
        ):
            value = response.headers.get(key)
            if value:
                self.send_header(key, value)
        self._cors()
        self.end_headers()
        total = 0
        try:
            while True:
                chunk = response.read(64 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_OUTPUT_BYTES:
                    # The headers may already be committed, so terminate the
                    # stream rather than pretending a complete artifact exists.
                    break
                self.wfile.write(chunk)
        finally:
            response.close()

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.end_headers()

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/health" and not urlsplit(self.path).query:
            if not UPSTREAM:
                return self._json(
                    503,
                    {
                        "interface_version": INTERFACE,
                        "status": "MOUTH_EXIT_UPSTREAM_NOT_CONFIGURED",
                        "role": "MOUTH_EXIT_PLUG",
                        "read_only": True,
                        "inbound_ready": True,
                        "outbound_ready": False,
                    },
                )
            try:
                request = urllib.request.Request(upstream_url("/health"), method="GET")
                try:
                    response = urllib.request.urlopen(request, timeout=10)
                except urllib.error.HTTPError as exc:
                    response = exc
                raw = response.read()
                response.close()
                try:
                    state = json.loads(raw.decode("utf-8"))
                except Exception:
                    state = {}
                ready = upstream_is_ready(response.status, state)
                return self._json(
                    200 if ready else 503,
                    {
                        "interface_version": INTERFACE,
                        "status": "MOUTH_EXIT_READY" if ready else "MOUTH_EXIT_UNAVAILABLE",
                        "role": "MOUTH_EXIT_PLUG",
                        "read_only": True,
                        "inbound_ready": True,
                        "outbound_ready": ready,
                        "server_side_save": False,
                        "upstream_status": response.status,
                        "upstream": state,
                    },
                )
            except Exception as exc:
                return self._json(
                    503,
                    {
                        "interface_version": INTERFACE,
                        "status": "MOUTH_EXIT_UNAVAILABLE",
                        "role": "MOUTH_EXIT_PLUG",
                        "read_only": True,
                        "inbound_ready": True,
                        "outbound_ready": False,
                        "error": str(exc),
                    },
                )

        if urlsplit(self.path).query:
            return self._json(404, {"status": "NOT_FOUND"})
        if allowed_output_path(path):
            try:
                return self._proxy("GET", path)
            except Exception as exc:
                return self._json(502, {"status": "EXIT_UPSTREAM_ERROR", "error": str(exc)})
        return self._json(404, {"status": "NOT_FOUND"})

    def do_HEAD(self):
        path = urlsplit(self.path).path
        if urlsplit(self.path).query or not allowed_output_path(path):
            return self._json(404, {"status": "NOT_FOUND"})
        try:
            return self._proxy("HEAD", path)
        except Exception as exc:
            return self._json(502, {"status": "EXIT_UPSTREAM_ERROR", "error": str(exc)})

    def do_POST(self):
        return self._method_not_allowed()

    def do_PUT(self):
        return self._method_not_allowed()

    def do_PATCH(self):
        return self._method_not_allowed()

    def do_DELETE(self):
        return self._method_not_allowed()

    def log_message(self, fmt, *args):
        pass


def serve(host=HOST, port=PORT):
    server = ThreadingHTTPServer((host, port), Handler)
    print(
        "MOUTH EXIT PLUG START host=%s port=%s upstream_configured=%s read_only=true"
        % (host, port, bool(UPSTREAM)),
        flush=True,
    )
    server.serve_forever()


if __name__ == "__main__":
    serve()
