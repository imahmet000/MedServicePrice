import http.cookiejar
import importlib.util
import json
import os
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

os.environ["DATABASE_URL"] = "postgresql://example"
SPEC = importlib.util.spec_from_file_location("msp_server", Path(__file__).resolve().parents[1] / "server.py")
server = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(server)

class FakeDB:
    def __init__(self):
        self.users = {}
        self.sessions = {}
        self.next_id = 1

    def __enter__(self): return self
    def __exit__(self, *_): pass
    def cursor(self): return FakeCursor(self)

class FakeCursor:
    def __init__(self, db): self.db, self.result = db, None
    def __enter__(self): return self
    def __exit__(self, *_): pass
    def execute(self, sql, values=()):
        if sql.startswith("INSERT INTO users"):
            username, first_name, last_name, phone, digest = values
            if username.lower() in self.db.users: raise server.errors.UniqueViolation()
            self.result = (self.db.next_id, username)
            self.db.users[username.lower()] = (self.db.next_id, username, digest, first_name, last_name, phone)
            self.db.next_id += 1
        elif sql.startswith("SELECT username,first_name,last_name,phone"):
            row=next((u for u in self.db.users.values() if u[0]==values[0]),None)
            self.result=(row[1],row[3],row[4],row[5]) if row else None
        elif sql.startswith("SELECT id,username,password_hash"):
            row=self.db.users.get(values[0].lower())
            self.result=row[:3] if row else None
        elif sql.startswith("INSERT INTO sessions"):
            token_hash, uid, expires = values
            self.db.sessions[token_hash] = (uid, expires)
        elif sql.startswith("SELECT u.id"):
            found = self.db.sessions.get(values[0])
            self.result = next(((u[0], u[1]) for u in self.db.users.values() if found and u[0] == found[0]), None)
        elif sql.startswith("SELECT u.role"):
            self.result = ("patient", None)
        elif sql.startswith("DELETE FROM sessions"):
            self.db.sessions.pop(values[0], None)
        else:
            raise AssertionError(sql)
    def fetchone(self): return self.result

class AuthFlowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = FakeDB()
        cls.patcher = patch.object(server, "connection", return_value=cls.db)
        cls.patcher.start()
        cls.http = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.thread = threading.Thread(target=cls.http.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = "http://127.0.0.1:" + str(cls.http.server_port)
    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown()
        cls.patcher.stop()
    def setUp(self):
        self.db.users.clear()
        self.db.sessions.clear()
        self.db.next_id = 1
        self.client = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    def request(self, path, payload=None):
        req = urllib.request.Request(self.base + path, data=None if payload is None else json.dumps(payload).encode(), headers={"Content-Type":"application/json"})
        try:
            with self.client.open(req) as r:
                return r.status, r.geturl(), r.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, e.geturl(), e.read().decode()
    def test_registration_login_logout_and_protected_home(self):
        code, url, _ = self.request("/index.html")
        self.assertIn("login.html", url)
        self.assertEqual(code, 200)
        code, _, data = self.request("/api/register", {"username":"Student1","password":"StrongPass123","first_name":"Әділхан","last_name":"Ахметжан","phone":"+7 700 000 0000"})
        self.assertEqual(code, 201, data)
        saved = self.db.users["student1"][2]
        self.assertNotIn("StrongPass123", saved)
        self.assertTrue(server.verify_password("StrongPass123", saved))
        self.assertEqual(self.request("/index.html")[0], 200)
        self.assertIn("MedServicePrice", self.request("/index.html")[2])
        self.assertEqual(self.request("/api/logout", {})[0], 200)
        self.assertEqual(self.request("/api/login", {"username":"Student1","password":"wrong"})[0], 401)
        self.assertEqual(self.request("/api/login", {"username":"student1","password":"StrongPass123"})[0], 200)
        self.assertEqual(self.request("/api/me")[0], 200)
    def test_empty_short_duplicate(self):
        self.assertEqual(self.request("/api/register", {"username":"","password":""})[0], 400)
        self.assertEqual(self.request("/api/register", {"username":"ab","password":"123"})[0], 400)
        self.assertEqual(self.request("/api/register", {"username":"Test","password":"LongPass123","first_name":"Test","last_name":"User"})[0], 201)
        self.assertEqual(self.request("/api/register", {"username":"test","password":"LongPass123","first_name":"Test","last_name":"User"})[0], 409)
        self.assertEqual(self.request("/api/login", {"username":"missing","password":"LongPass123"})[0], 401)
        self.assertEqual(self.request("/api/register", {"username":123,"password":"LongPass123"})[0], 400)

if __name__ == "__main__":
    unittest.main()
