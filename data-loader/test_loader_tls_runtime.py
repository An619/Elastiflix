"""Real Python Elasticsearch client against a synthetic local HTTPS server.

Requires data-loader/pip-requirements.txt and OpenSSL; skipped otherwise. Never
connects to Elasticsearch, AWS, the network beyond loopback, or existing data.
"""
import importlib.util
import json
import shutil
import ssl
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

try:
    from elasticsearch import Elasticsearch, AuthenticationException
    from elastic_transport import TlsError
    from tqdm import tqdm  # noqa: F401 - loader dependency
except ImportError:
    Elasticsearch = None

ROOT = Path(__file__).resolve().parent


@unittest.skipUnless(Elasticsearch and shutil.which("openssl"), "requires loader dependencies and OpenSSL; not a TLS pass")
class LoaderTLSRuntimeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = tempfile.TemporaryDirectory()
        folder = Path(cls.directory.name)
        cls.cert, key = folder / "cert.pem", folder / "key.pem"
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                        "-subj", "/CN=127.0.0.1", "-addext", "subjectAltName=IP:127.0.0.1",
                        "-keyout", str(key), "-out", str(cls.cert)], check=True, capture_output=True, timeout=30)
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                authorized = self.headers.get("Authorization") == "ApiKey c3ludGhldGlj"
                payload = json.dumps({"version": {"number": "9.1.0"}} if authorized else {"error": "unauthorized"}).encode()
                self.send_response(200 if authorized else 401)
                self.send_header("Content-Type", "application/json")
                self.send_header("X-Elastic-Product", "Elasticsearch")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
            def log_message(self, *args):
                pass
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(str(cls.cert), str(key))
        cls.server.socket = context.wrap_socket(cls.server.socket, server_side=True)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        spec = importlib.util.spec_from_file_location("runtime_loader", ROOT / "index-data.py")
        cls.loader = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.loader)

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=5)
        cls.directory.cleanup()

    def client(self, host, key="c3ludGhldGlj", ca=None):
        env = {"ES_SECURITY_MODE": "tls", "ES_API_KEY_FILE": self.loader.API_KEY_FILE,
               "ES_CA_FILE": self.loader.CA_FILE}
        cert = self.cert.read_text(encoding="utf-8") if ca is None else ca
        opts = self.loader.elasticsearch_options(host, env,
            lambda path, limit: key if path == self.loader.API_KEY_FILE else cert)
        return Elasticsearch(**opts, max_retries=0)

    def test_real_client_verifies_ca_hostname_and_key(self):
        port = self.server.server_port
        client = self.client(f"https://127.0.0.1:{port}")
        try:
            self.assertEqual(client.info()["version"]["number"], "9.1.0")
        finally:
            client.close()
        denied = self.client(f"https://127.0.0.1:{port}", key="cmV2b2tlZA==")
        try:
            with self.assertRaises(AuthenticationException):
                denied.info()
        finally:
            denied.close()
        wrong_hostname = self.client(f"https://localhost:{port}")
        try:
            with self.assertRaises(TlsError):
                wrong_hostname.info()
        finally:
            wrong_hostname.close()
        # A valid but unrelated trust anchor must fail verification too.
        folder = Path(self.directory.name)
        other_cert, other_key = folder / "other.pem", folder / "other-key.pem"
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                        "-subj", "/CN=unrelated", "-keyout", str(other_key), "-out", str(other_cert)],
                       check=True, capture_output=True, timeout=30)
        wrong_ca = self.client(f"https://127.0.0.1:{port}", ca=other_cert.read_text(encoding="utf-8"))
        try:
            with self.assertRaises(TlsError):
                wrong_ca.info()
        finally:
            wrong_ca.close()
