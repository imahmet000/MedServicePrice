"""Local interface preview with a disposable in-memory test adapter."""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["DATABASE_URL"] = "postgresql://preview-unused"
from test_auth import FakeDB, server

preview_db = FakeDB()
server.connection = lambda: preview_db
server.PORT = 8001
print("Preview: http://127.0.0.1:8001/login.html", flush=True)
server.ThreadingHTTPServer(("127.0.0.1", 8001), server.Handler).serve_forever()
