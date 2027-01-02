"""Contract tests for the separate read-only Mouth Exit Plug."""

import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import exit_gateway as exit_plug


JOB_ID = "a" * 32
ZIP_PATH = "/sandbox-output/sandbox-tracks-%s.zip" % JOB_ID
ZIP_BYTES = b"PK\x03\x04verified-sandbox-output"


class FakeComposer(BaseHTTPRequestHandler):
    post_count = 0

    def do_GET(self):
        if self.path == "/health":
            self._send(200, b'{"status":"COMPOSER_READY","outbound_ready":true}')
        elif self.path == "/jobs/" + JOB_ID:
            payload = {
                "status": "complete",
                "http_status": 200,
                "result": {
                    "audio_rendered": True,
                    "sandbox_output_handoff": {
                        "status": "SANDBOX_TRACKS_EXPORTED",
                        "download_url": ZIP_PATH,
                        "archive_sha256": "0" * 64,
                        "manifest_sha256": "1" * 64,
                        "track_count": 1,
                    },
                },
            }
            self._send(200, json.dumps(payload).encode("utf-8"), "application/json")
        elif self.path == ZIP_PATH:
            self._send(200, ZIP_BYTES, "application/zip", 'attachment; filename="sandbox-tracks.zip"')
        else:
            self._send(404, b"not found")

    def do_HEAD(self):
        if self.path == ZIP_PATH:
            self._send(200, ZIP_BYTES, "application/zip", 'attachment; filename="sandbox-tracks.zip"', head=True)
        elif self.path == "/jobs/" + JOB_ID:
            self._send(200, b"{}", "application/json", head=True)
        else:
            self._send(404, b"", head=True)

    def do_POST(self):
        type(self).post_count += 1
        self._send(500, b"POST must never be reached")

    def _send(self, status, body, content_type="application/octet-stream", disposition=None, head=False):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        if disposition:
            self.send_header("Content-Disposition", disposition)
        self.end_headers()
        if not head:
            self.wfile.write(body)

    def log_message(self, *args):
        pass


class ExitPlugContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.upstream = ThreadingHTTPServer(("127.0.0.1", 0), FakeComposer)
        cls.upstream_thread = threading.Thread(target=cls.upstream.serve_forever, daemon=True)
        cls.upstream_thread.start()
        cls.previous_upstream = exit_plug.UPSTREAM
        exit_plug.UPSTREAM = "http://127.0.0.1:%s" % cls.upstream.server_port
        cls.proxy = ThreadingHTTPServer(("127.0.0.1", 0), exit_plug.Handler)
        cls.proxy_thread = threading.Thread(target=cls.proxy.serve_forever, daemon=True)
        cls.proxy_thread.start()
        cls.base = "http://127.0.0.1:%s" % cls.proxy.server_port

    @classmethod
    def tearDownClass(cls):
        cls.proxy.shutdown()
        cls.upstream.shutdown()
        cls.proxy.server_close()
        cls.upstream.server_close()
        exit_plug.UPSTREAM = cls.previous_upstream

    def test_health_declares_read_only_exit_role(self):
        with urlopen(self.base + "/health") as response:
            payload = json.load(response)
        self.assertEqual(payload["status"], "MOUTH_EXIT_READY")
        self.assertEqual(payload["role"], "MOUTH_EXIT_PLUG")
        self.assertTrue(payload["read_only"])
        self.assertFalse(payload["server_side_save"])

    def test_job_status_is_read_only_and_relayed(self):
        with urlopen(self.base + "/jobs/" + JOB_ID) as response:
            self.assertEqual(response.status, 200)
            payload = json.load(response)
        self.assertEqual(payload["status"], "complete")
        self.assertEqual(payload["result"]["sandbox_output_handoff"]["download_url"], ZIP_PATH)

    def test_zip_is_streamed_with_download_headers(self):
        with urlopen(self.base + ZIP_PATH) as response:
            self.assertEqual(response.status, 200)
            self.assertEqual(response.read(), ZIP_BYTES)
            self.assertEqual(response.headers["Content-Disposition"], 'attachment; filename="sandbox-tracks.zip"')

    def test_head_is_allowed_only_for_output_routes(self):
        with urlopen(Request(self.base + ZIP_PATH, method="HEAD")) as response:
            self.assertEqual(response.status, 200)
            self.assertEqual(response.read(), b"")
        with self.assertRaises(HTTPError) as caught:
            urlopen(Request(self.base + "/genres", method="HEAD"))
        self.assertEqual(caught.exception.code, 404)

    def test_entry_and_mutating_routes_are_blocked(self):
        for path in ("/jobs", "/compose", "/plug", "/save", "/genres"):
            with self.assertRaises(HTTPError) as caught:
                urlopen(Request(self.base + path, data=b"{}", method="POST"))
            self.assertEqual(caught.exception.code, 405, path)
        self.assertEqual(FakeComposer.post_count, 0)

    def test_non_output_get_routes_are_blocked(self):
        for path in ("/genres", "/audio/test.wav", "/compose", "/jobs/not-a-job"):
            with self.assertRaises(HTTPError) as caught:
                urlopen(self.base + path)
            self.assertEqual(caught.exception.code, 404, path)


if __name__ == "__main__":
    unittest.main()
