"""MedServicePrice coursework: registration, login and protected pages."""
import hashlib
import hmac
import json
import os
import re
import secrets
from datetime import datetime, timedelta, timezone
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import psycopg2
from psycopg2 import errors

import api
import favorites
from catalog import fetch_catalog, fetch_clinic

ROOT = Path(__file__).resolve().parent
DATABASE_URL = os.environ.get("DATABASE_URL") or (ROOT / ".local/database_url").read_text().strip()
HOST = "127.0.0.1"
PORT = int(os.environ.get("PORT", "8000"))
MAX_BODY = 4096
PUBLIC = {"login.html", "register.html", "partners.html", "css/style.css", "css/auth.css", "js/auth.js", "js/partners.js"}
PROTECTED = {"index.html", "results.html", "clinic.html", "appointments.html", "cabinet.html", "js/app.js", "js/features.js", "js/b2b.js"}
# Practice 10 fixes: both spellings of the local address are the same site for the browser
ALLOWED_ORIGINS = {f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}"}
SECURITY_HEADERS = (
    ("X-Frame-Options", "DENY"),
    ("Content-Security-Policy", "default-src 'self'; style-src 'self'; img-src 'self' data:; base-uri 'self'; form-action 'self'; frame-ancestors 'none'"),
    ("Referrer-Policy", "no-referrer"),
)
MIME = {".html":"text/html; charset=utf-8", ".css":"text/css; charset=utf-8", ".js":"text/javascript; charset=utf-8"}

def password_hash(password, salt=None):
    salt = salt or secrets.token_bytes(16)
    key = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 260000)
    return f"pbkdf2_sha256$260000${salt.hex()}${key.hex()}"

def verify_password(password, encoded):
    try:
        algorithm, iterations, salt, stored = encoded.split("$")
        if algorithm != "pbkdf2_sha256" or int(iterations) != 260000:
            return False
        attempt = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(iterations))
        return hmac.compare_digest(attempt, bytes.fromhex(stored))
    except (ValueError, TypeError):
        return False

def connection():
    return psycopg2.connect(DATABASE_URL, connect_timeout=5)

class Handler(BaseHTTPRequestHandler):
    def end_headers(self):
        # one place for every response: JSON, static files, redirects and error pages
        for name, value in SECURITY_HEADERS:
            self.send_header(name, value)
        super().end_headers()

    def reply(self, status, data, cookie=None):
        raw = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if cookie: self.send_header("Set-Cookie", cookie)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def redirect(self, target):
        self.send_response(HTTPStatus.SEE_OTHER)
        self.send_header("Location", target)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def token(self):
        cookie = SimpleCookie()
        try: cookie.load(self.headers.get("Cookie", ""))
        except Exception: return ""
        return cookie["msp_session"].value if "msp_session" in cookie else ""

    def user(self):
        token = self.token()
        if len(token) != 64: return None
        digest = hashlib.sha256(token.encode()).hexdigest()
        with connection() as db, db.cursor() as cur:
            cur.execute("SELECT u.id, u.username FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token_hash=%s AND s.expires_at>now()", (digest,))
            return cur.fetchone()

    def do_GET(self):
        path = urlsplit(self.path).path.lstrip("/") or "index.html"
        if path == "api/me":
            user = self.user()
            if not user:
                return self.reply(401, {"error":"Кіру қажет"})
            with connection() as db, db.cursor() as cur:
                cur.execute("SELECT username,first_name,last_name,phone FROM users WHERE id=%s",(user[0],))
                row=cur.fetchone()
                extra = api.me_extra(cur, user[0])
            return self.reply(200, {"username":row[0],"first_name":row[1],"last_name":row[2],"phone":row[3],**extra})
        if path == "api/catalog":
            return self.catalog()
        if path == "api/favorites":
            return self.favorite_ids()
        if path in api.GET_ROUTES:
            query = parse_qs(urlsplit(self.path).query)
            return self.guarded(lambda db: api.GET_ROUTES[path](db, self.current_user[0], query))
        if path.startswith("api/clinic/"):
            return self.clinic_detail(path.rsplit("/",1)[-1])
        if path not in PUBLIC | PROTECTED:
            return self.send_error(404)
        user = self.user()
        if path in PROTECTED and not user:
            return self.redirect("/login.html")
        if path in {"login.html", "register.html"} and user:
            return self.redirect("/index.html")
        file = ROOT / path
        data = file.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", MIME[file.suffix])
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        path = urlsplit(self.path).path
        if path not in {"/api/register", "/api/login", "/api/logout", "/api/favorites/add", "/api/favorites/remove"} | set(api.ROUTES):
            return self.send_error(404)
        origin = self.headers.get("Origin")
        if origin and origin not in ALLOWED_ORIGINS:
            return self.reply(403, {"error":"Рұқсат етілмеген сұрау"})
        try:
            length = int(self.headers.get("Content-Length", "0") or 0)
        except ValueError:
            return self.reply(400, {"error":"Сұрау пішімі қате"})
        if length < 0 or length > MAX_BODY:
            return self.reply(413, {"error":"Сұрау тым үлкен"})
        if path.startswith("/api/favorites/"):
            return self.favorite_change(path.rsplit("/", 1)[-1], length)
        if path in api.ROUTES:
            return self.json_route(path, length)
        if path == "/api/logout":
            token = self.token()
            if token:
                with connection() as db, db.cursor() as cur:
                    cur.execute("DELETE FROM sessions WHERE token_hash=%s", (hashlib.sha256(token.encode()).hexdigest(),))
            return self.reply(200, {"ok":True}, "msp_session=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0")
        try:
            body = json.loads(self.rfile.read(length))
            username = body.get("username", "")
            password = body.get("password", "")
            first_name = body.get("first_name", "")
            last_name = body.get("last_name", "")
            phone = body.get("phone", "")
        except (ValueError, AttributeError, TypeError):
            return self.reply(400, {"error":"Сұрау пішімі қате"})
        if not all(isinstance(v,str) for v in (username,password,first_name,last_name,phone)):
            return self.reply(400, {"error":"Мәлімет пішімі жарамсыз"})
        if any("\x00" in v for v in (username,password,first_name,last_name,phone)):
            return self.reply(400, {"error":"Мәлімет пішімі жарамсыз"})  # PostgreSQL cannot store NUL characters
        username,first_name,last_name,phone = (v.strip() for v in (username,first_name,last_name,phone))
        if not username or not password:
            return self.reply(400, {"error":"Логин мен құпиясөзді енгізіңіз"})
        if len(username)>80 or len(password)>128 or len(first_name)>80 or len(last_name)>80:
            return self.reply(400, {"error":"Мәлімет ұзындығы жарамсыз"})
        if path == "/api/register":
            if not first_name or not last_name:
                return self.reply(400,{"error":"Аты мен тегін енгізіңіз"})
            if phone and not (re.fullmatch(r"\+?[0-9 ()-]{7,20}",phone) and sum(c.isdigit() for c in phone) >= 7):
                return self.reply(400,{"error":"Телефон нөмірінің пішімі дұрыс емес"})
        if path == "/api/register":
            if len(username)<3 or len(password)<8:
                return self.reply(400, {"error":"Логин кемінде 3, құпиясөз кемінде 8 таңба болсын"})
            try:
                with connection() as db, db.cursor() as cur:
                    cur.execute("INSERT INTO users(username,first_name,last_name,phone,password_hash) VALUES (%s,%s,%s,%s,%s) RETURNING id,username", (username,first_name,last_name,phone,password_hash(password)))
                    user = cur.fetchone()
            except errors.UniqueViolation:
                return self.reply(409, {"error":"Бұл логин тіркелген"})
        else:
            with connection() as db, db.cursor() as cur:
                cur.execute("SELECT id,username,password_hash FROM users WHERE lower(username)=lower(%s)", (username,))
                row=cur.fetchone()
            if not row or not verify_password(password,row[2]):
                return self.reply(401, {"error":"Логин немесе құпиясөз қате"})
            user=row[:2]
        token=secrets.token_hex(32)
        with connection() as db, db.cursor() as cur:
            cur.execute("INSERT INTO sessions(token_hash,user_id,expires_at) VALUES (%s,%s,%s)",(hashlib.sha256(token.encode()).hexdigest(),user[0],datetime.now(timezone.utc)+timedelta(days=7)))
        return self.reply(200 if path.endswith("login") else 201, {"ok":True,"username":user[1]}, f"msp_session={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age=604800")

    def json_route(self, path, length):
        """Generic JSON POST: parse, check the object shape, run the handler, map errors to statuses."""
        raw = self.rfile.read(length)
        try:
            body = json.loads(raw)
        except ValueError:
            return self.reply(400, {"error": "Сұрау пішімі қате"})
        if not isinstance(body, dict):
            return self.reply(400, {"error": "Сұрау пішімі қате"})
        handler, needs_login = api.ROUTES[path]
        if needs_login:
            return self.guarded(lambda db: api.run(handler, db, self.current_user[0], body))
        if not self.rate_ok(path):
            return self.reply(429, {"error": "Сұраулар тым жиі. Кейінірек қайталаңыз"})
        try:
            db = connection()
            try:
                status, data = api.run(handler, db, None, body)
            finally:
                db.close()
        except psycopg2.Error:
            return self.reply(503, {"error": "Дерекқор қолжетімсіз"})
        return self.reply(status, data)

    HITS = {}

    def rate_ok(self, key, limit=8, window=3600):
        """In-memory limit for public forms: at most `limit` requests per client address and hour."""
        import time
        now, ip = time.time(), self.client_address[0]
        hits = [t for t in Handler.HITS.get((key, ip), []) if now - t < window]
        if len(hits) >= limit:
            Handler.HITS[(key, ip)] = hits
            return False
        hits.append(now); Handler.HITS[(key, ip)] = hits
        return True

    def catalog(self):
        return self.guarded(lambda db: (200, fetch_catalog(db)))

    def clinic_detail(self, source_key):
        def work(db):
            data = fetch_clinic(db, source_key, self.current_user[0])
            return (200, data) if data else (404, {"error": "Клиника табылмады"})
        return self.guarded(work)

    def favorite_ids(self):
        return self.guarded(lambda db: (200, {"ids": favorites.list_ids(db, self.current_user[0])}))

    def favorite_change(self, action, length):
        """POST /api/favorites/add|remove  {"offer_id": int} -> {"ok": true, "changed": bool}."""
        raw = self.rfile.read(length)
        def work(db):
            try:
                offer_id = json.loads(raw).get("offer_id")
            except (ValueError, AttributeError, TypeError):
                return 400, {"error": "Сұрау пішімі қате"}
            try:
                changed = (favorites.add if action == "add" else favorites.remove)(db, self.current_user[0], offer_id)
            except ValueError as e:
                return 400, {"error": str(e)}
            except LookupError as e:
                return 404, {"error": str(e)}
            return 200, {"ok": True, "changed": changed}
        return self.guarded(work)

    def guarded(self, work):
        """Auth check + database call; a database failure becomes 503, never a crashed handler."""
        try:
            self.current_user = self.user()
            if not self.current_user:
                return self.reply(401, {"error": "Кіру қажет"})
            db = connection()
            try:
                status, data = work(db)
            finally:
                db.close()
        except psycopg2.Error:
            return self.reply(503, {"error": "Дерекқор қолжетімсіз"})
        return self.reply(status, data)

if __name__=="__main__":
    with connection() as db, db.cursor() as cur:
        cur.execute("SELECT to_regclass('public.users')")
        if not cur.fetchone()[0]: raise SystemExit("Алдымен python3 scripts/setup_local.py орындаңыз")
    print(f"MedServicePrice: http://{HOST}:{PORT}/login.html",flush=True)
    ThreadingHTTPServer((HOST,PORT),Handler).serve_forever()
