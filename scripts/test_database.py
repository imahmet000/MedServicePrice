"""Run integration tests in a fresh temporary database on the configured local cluster."""
import os
import subprocess
import sys
import uuid
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit
import psycopg2
from psycopg2 import sql

root=Path(__file__).resolve().parents[1]
url=os.environ.get('DATABASE_URL') or (root/'.local/database_url').read_text().strip()
parts=urlsplit(url)
if parts.hostname not in ('localhost','127.0.0.1','::1'):
    raise SystemExit('This helper only creates a temporary database on localhost')
admin=urlunsplit((parts.scheme,parts.netloc,'/postgres',parts.query,parts.fragment))
name='msp_test_'+uuid.uuid4().hex
conn=psycopg2.connect(admin); conn.autocommit=True
try:
    with conn.cursor() as cur: cur.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(name)))
    env=dict(os.environ, MSP_TEST_DATABASE_URL=urlunsplit((parts.scheme,parts.netloc,'/'+name,parts.query,parts.fragment)), PYTHONDONTWRITEBYTECODE='1')
    result=subprocess.run([sys.executable,'-m','unittest','discover','-s','tests','-p','test_*integration.py','-v'],cwd=root,env=env)
finally:
    with conn.cursor() as cur: cur.execute(sql.SQL('DROP DATABASE IF EXISTS {}').format(sql.Identifier(name)))
    conn.close()
if result.returncode: sys.exit(result.returncode)
