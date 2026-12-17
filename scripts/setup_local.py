"""Create an isolated local PostgreSQL cluster for this coursework."""
import os
import secrets
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / ".local"
DATA = LOCAL / "pgdata"
BIN = Path("/Applications/Postgres.app/Contents/Versions/19/bin")
PORT = int(os.environ.get("MSP_PG_PORT", "55432"))

def binary(name):
    path = shutil.which(name) or str(BIN / name)
    if not Path(path).is_file():
        raise SystemExit("PostgreSQL 19 (Postgres.app) қажет: " + name)
    return path

def run(*args, env=None):
    subprocess.run(args, check=True, env=env)

def main():
    LOCAL.mkdir(exist_ok=True)
    password_file = LOCAL / "password"
    if not DATA.exists():
        password_file.write_text(secrets.token_urlsafe(32) + "\n")
        password_file.chmod(0o600)
        run(binary("initdb"), "-D", str(DATA), "-U", "msp_demo", "--auth=scram-sha-256", "--pwfile", str(password_file))
    if not password_file.exists():
        raise SystemExit("Құпиясөз файлы табылмады. .local бумасын тексеріңіз.")
    password = password_file.read_text().strip()
    own_running = subprocess.run([binary("pg_ctl"), "-D", str(DATA), "status"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
    probe = subprocess.run([binary("pg_isready"), "-h", "127.0.0.1", "-p", str(PORT)], stdout=subprocess.DEVNULL)
    if not own_running and not probe.returncode:
        raise SystemExit(f"Порт {PORT} занят другим PostgreSQL. Укажите свободный MSP_PG_PORT; существующий сервер не изменён.")
    if not own_running:
        run(binary("pg_ctl"), "-D", str(DATA), "-l", str(LOCAL / "postgres.log"), "-o", f"-h 127.0.0.1 -p {PORT}", "start")
    env = dict(os.environ, PGPASSWORD=password)
    db_exists = subprocess.run([binary("psql"), "-h", "127.0.0.1", "-p", str(PORT), "-U", "msp_demo", "-d", "postgres", "-Atqc", "SELECT 1 FROM pg_database WHERE datname='medserviceprice'"], capture_output=True, text=True, check=True, env=env).stdout.strip()
    if not db_exists:
        run(binary("createdb"), "-h", "127.0.0.1", "-p", str(PORT), "-U", "msp_demo", "medserviceprice", env=env)
    run(binary("psql"), "-h", "127.0.0.1", "-p", str(PORT), "-U", "msp_demo", "-d", "medserviceprice", "-v", "ON_ERROR_STOP=1", "-f", str(ROOT / "schema.sql"), env=env)
    config = LOCAL / "database_url"
    config.write_text(f"postgresql://msp_demo:{quote(password, safe='')}@127.0.0.1:{PORT}/medserviceprice\n")
    config.chmod(0o600)
    print(f"PostgreSQL дайын: medserviceprice, 127.0.0.1:{PORT}")

if __name__ == "__main__":
    main()
