"""Synthetic TLS origin exercised only in tests."""
import gzip
import os
import shutil
import socket
import ssl
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from app.net import FetchError, fetch

OPENSSL = os.getenv("DIDEBAN_TEST_OPENSSL") or shutil.which("openssl")


class SyntheticPage(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/robots.txt":
            self.send_error(404)
            return
        if self.path == "/listing":
            self.send_response(302)
            self.send_header("Location", "/notice")
            self.end_headers()
            return
        if self.path == "/outside":
            self.send_response(302)
            self.send_header("Location", "https://unreviewed.example.org/notice")
            self.end_headers()
            return
        body = b"notice" if self.path == "/notice" else b"x" * 2_000_001
        encoded = gzip.compress(body)
        self.send_response(200)
        self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def log_message(self, *_):
        pass


@unittest.skipUnless(OPENSSL, "requires OpenSSL for an isolated test certificate")
class HTTPSRegression(unittest.TestCase):
    def test_real_tls_redirect_and_decoded_limit(self):
        with tempfile.TemporaryDirectory() as workspace:
            certificate = Path(workspace) / "peer.pem"
            key = Path(workspace) / "peer-key.pem"
            subprocess.run([
                OPENSSL, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                "-subj", "/CN=example.org", "-addext", "subjectAltName=DNS:example.org",
                "-keyout", str(key), "-out", str(certificate),
            ], check=True, capture_output=True, timeout=20)
            server_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            server_context.load_cert_chain(certificate, key)
            client_context = ssl.create_default_context(cafile=str(certificate))
            with ThreadingHTTPServer(("127.0.0.1", 0), SyntheticPage) as server:
                server.socket = server_context.wrap_socket(server.socket, server_side=True)
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                self.addCleanup(thread.join, 2)
                endpoints = [(socket.AF_INET, socket.SOCK_STREAM, 0, "", server.server_address)]
                source = {"host": "example.org", "path_prefix": "/", "delay_seconds": 0}
                try:
                    with (patch("app.net.addresses", return_value=endpoints) as resolved,
                          patch("app.net.ssl.create_default_context", return_value=client_context)):
                        url, _, body = fetch("https://example.org/listing", source, "Dideban/test")
                        self.assertEqual((url, body), ("https://example.org/notice", b"notice"))
                        self.assertEqual(resolved.call_count, 3)
                        with self.assertRaisesRegex(FetchError, "out_of_scope"):
                            fetch("https://example.org/outside", source, "Dideban/test")
                        self.assertEqual(resolved.call_count, 5)
                        with self.assertRaisesRegex(FetchError, "size_limit"):
                            fetch("https://example.org/large", source, "Dideban/test")
                finally:
                    server.shutdown()
