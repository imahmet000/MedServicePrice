"""Practice 10: regression tests for the defects found during system testing (BUG-01 ... BUG-05).

They need no database: the authentication layer runs against the in-memory adapter from test_auth.
"""
import json
import socket
import unittest
from http.server import ThreadingHTTPServer
import threading
from unittest.mock import patch

from test_auth import FakeDB, server


def raw_request(port, text):
    s = socket.create_connection(("127.0.0.1", port), timeout=5)
    s.sendall(text.encode() if isinstance(text, str) else text)
    buf = b""
    try:
        while True:
            chunk = s.recv(65536)
            if not chunk: break
            buf += chunk
    except OSError:
        pass
    s.close()
    return buf


def status(raw):
    return int(raw.split(b" ", 2)[1]) if raw.startswith(b"HTTP") else 0


class RegressionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = FakeDB()
        cls.patcher = patch.object(server, "connection", return_value=cls.db)
        cls.patcher.start()
        cls.http = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=cls.http.serve_forever, daemon=True).start()
        cls.port = cls.http.server_port
        # the handler compares Origin with the real port; the test server uses a random one
        cls.origins = patch.object(server, "ALLOWED_ORIGINS", {f"http://127.0.0.1:{cls.port}", f"http://localhost:{cls.port}"}, create=True)
        cls.origins.start()

    @classmethod
    def tearDownClass(cls):
        cls.origins.stop(); cls.http.shutdown(); cls.patcher.stop()

    def setUp(self):
        self.db.users.clear(); self.db.sessions.clear(); self.db.next_id = 1

    def post(self, path, body, headers=None, length=None):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        head = {"Host": "x", "Content-Type": "application/json", "Content-Length": str(len(data) if length is None else length),
                "Connection": "close"}
        head.update(headers or {})
        request = f"POST {path} HTTP/1.1\r\n" + "".join(f"{k}: {v}\r\n" for k, v in head.items()) + "\r\n"
        return raw_request(self.port, request.encode() + data)

    def good(self, **extra):
        body = {"username": "student1", "password": "StrongPass123", "first_name": "A", "last_name": "B"}
        body.update(extra); return body

    # BUG-01: a non-numeric Content-Length used to drop the connection without any answer
    def test_bug01_bad_content_length(self):
        for value in ("abc", "1x", "", "-5"):
            self.assertIn(status(self.post("/api/login", {"username": "a", "password": "b"}, length=value)), (400, 413), value)

    # BUG-02: a NUL character reached PostgreSQL and raised an unhandled ValueError
    def test_bug02_nul_character(self):
        self.assertEqual(status(self.post("/api/register", self.good(username="ab\u0000cd"))), 400)
        self.assertEqual(status(self.post("/api/register", self.good(first_name="A\u0000"))), 400)
        self.assertEqual(status(self.post("/api/login", {"username": "a\u0000b", "password": "x"})), 400)
        self.assertEqual(self.db.users, {})

    # BUG-03: a phone made of punctuation passed the format check
    def test_bug03_phone_needs_digits(self):
        for phone in ("-------", "(((((((", "+ ( ) - - -"):
            self.assertEqual(status(self.post("/api/register", self.good(phone=phone))), 400, phone)
        self.assertEqual(status(self.post("/api/register", self.good(phone="+7 (700) 123-45-67"))), 201)

    # BUG-04: the site opened as http://localhost:PORT could not log in (Origin rejected)
    def test_bug04_localhost_origin(self):
        ok = self.post("/api/register", self.good(), {"Origin": f"http://localhost:{self.port}"})
        self.assertEqual(status(ok), 201)
        self.assertEqual(status(self.post("/api/login", {"username": "student1", "password": "StrongPass123"}, {"Origin": f"http://127.0.0.1:{self.port}"})), 200)
        for evil in ("http://evil.example", f"http://localhost.evil.example:{self.port}", "null", "http://localhost:1"):
            self.assertEqual(status(self.post("/api/login", {"username": "a", "password": "b"}, {"Origin": evil})), 403, evil)

    # BUG-05: no anti-clickjacking / content security headers
    def test_bug05_security_headers(self):
        responses = [raw_request(self.port, "GET /login.html HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n"),
                     raw_request(self.port, "GET /api/me HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n"),
                     raw_request(self.port, "GET /index.html HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n"),
                     raw_request(self.port, "GET /nothing HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n")]
        for r in responses:
            head = r.split(b"\r\n\r\n")[0].decode().lower()
            self.assertIn("x-frame-options: deny", head)
            self.assertIn("content-security-policy:", head)
            self.assertIn("frame-ancestors 'none'", head)


if __name__ == "__main__":
    unittest.main()
