"""Integration tests: file -> validation -> import -> catalog -> HTTP, with real PostgreSQL.

Run: .venv/bin/python scripts/test_database.py   (creates and drops a temporary database)
"""
import copy
import importlib.util
import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import uuid
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import psycopg2
from psycopg2 import sql

from catalog import fetch_catalog, fetch_clinic
from db import migrate
from parsers.refresh_sources import load_sources
from pipeline import run_import_scenario

ROOT = Path(__file__).resolve().parents[1]
URL = os.environ.get('MSP_TEST_DATABASE_URL')
SOURCE_KEY = 'epifanov-almaty-consultations'
CLINIC_KEY = None


def count(db, query, *args):
    with db, db.cursor() as cur:
        cur.execute(query, args)
        return cur.fetchone()[0]


@unittest.skipUnless(URL, 'Set MSP_TEST_DATABASE_URL (use scripts/test_database.py)')
class IntegrationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema = 'msp_it_' + uuid.uuid4().hex
        cls.db = psycopg2.connect(URL)
        with cls.db, cls.db.cursor() as cur:
            cur.execute(sql.SQL('CREATE SCHEMA {}').format(sql.Identifier(cls.schema)))
            cur.execute(sql.SQL('SET search_path TO {}').format(sql.Identifier(cls.schema)))
        migrate(cls.db)
        cls.sources = load_sources()
        cls.good = ROOT / 'data/reviewed/epifanov.json'
        cls.batch = json.loads(cls.good.read_text())
        cls.tmp = tempfile.TemporaryDirectory()

    @classmethod
    def tearDownClass(cls):
        cls.db.rollback()
        with cls.db, cls.db.cursor() as cur:
            cur.execute(sql.SQL('DROP SCHEMA {} CASCADE').format(sql.Identifier(cls.schema)))
        cls.db.close()
        cls.tmp.cleanup()

    def write(self, batch, name='batch.json'):
        path = Path(self.tmp.name) / name
        path.write_text(batch if isinstance(batch, str) else json.dumps(batch, ensure_ascii=False))
        return path

    def offers(self):
        return count(self.db, 'SELECT count(*) FROM offers')

    # 1. main scenario, valid data
    def test_1_main_scenario_valid_data(self):
        result = run_import_scenario(self.db, self.good, self.sources)
        self.assertTrue(result['ok'], result)
        self.assertEqual((result['imported'], result['offers_visible']), (6, 6))
        self.assertEqual(self.offers(), 6)

    # 2. main scenario, bad data: nothing changes, failure is reported by stage
    def test_2_main_scenario_bad_data(self):
        before = self.offers()
        bad = copy.deepcopy(self.batch); bad['rows'][0]['price'] = -1
        result = run_import_scenario(self.db, self.write(bad), self.sources)
        self.assertEqual((result['ok'], result['stage']), (False, 'validate'))
        wrong_adapter = copy.deepcopy(self.batch)
        for r in wrong_adapter['rows']: r['category'] = 'Анализы'
        result = run_import_scenario(self.db, self.write(wrong_adapter), self.sources)
        self.assertEqual((result['ok'], result['stage']), (False, 'validate'))
        self.assertEqual(self.offers(), before)

    # 3. input -> processing: missing file, broken JSON, empty rows, unknown source
    def test_3_input_to_processing(self):
        cases = {'missing': Path(self.tmp.name) / 'nope.json', 'broken': self.write('{not json', 'b.json'),
                 'list': self.write('[]', 'l.json')}
        for name, path in cases.items():
            r = run_import_scenario(self.db, path, self.sources)
            self.assertEqual((r['ok'], r['stage']), (False, 'load'), name)
        empty = copy.deepcopy(self.batch); empty['rows'] = []
        r = run_import_scenario(self.db, self.write(empty, 'e.json'), self.sources)
        self.assertEqual((r['ok'], r['stage']), (False, 'validate'))
        unknown = copy.deepcopy(self.batch); unknown['source_key'] = 'no-such-source'
        r = run_import_scenario(self.db, self.write(unknown, 'u.json'), self.sources)
        self.assertEqual((r['ok'], r['stage']), (False, 'load'))

    # 4. processing -> storage: replay is idempotent, newer partial snapshot updates and withdraws
    def test_4_processing_to_storage(self):
        again = run_import_scenario(self.db, self.good, self.sources)
        self.assertTrue(again['ok']); self.assertEqual(again['imported'], 0)  # not newer than last success
        from datetime import datetime, timezone
        newer = copy.deepcopy(self.batch)
        newer['observed_at'] = datetime.now(timezone.utc).isoformat()
        newer['complete'] = False
        newer['rows'] = newer['rows'][:1]
        newer['rows'][0]['price'] += 100
        newer['withdrawn'] = [self.batch['rows'][1]['key']]
        r = run_import_scenario(self.db, self.write(newer, 'n.json'), self.sources)
        self.assertTrue(r['ok'], r)
        self.assertEqual(r['offers_visible'], 5)
        self.assertEqual(count(self.db, 'SELECT count(*) FROM offer_history'), 2)
        self.assertEqual(count(self.db, "SELECT price_kzt FROM offers WHERE external_key=%s", self.batch['rows'][0]['key']),
                         self.batch['rows'][0]['price'] + 100)

    # 5. storage -> display: saved data is returned by the catalog component, in API format
    def test_5_storage_to_display(self):
        key = next(s['clinic']['key'] for s in self.sources if s['key'] == SOURCE_KEY)
        detail = fetch_clinic(self.db, key)
        self.assertEqual(len(detail['offers']), 6)
        one = detail['offers'][0]
        self.assertIsInstance(one['price'], int); self.assertTrue(one['checked_at'].endswith('+00:00') or '+' in one['checked_at'])
        self.assertEqual(sum(1 for o in detail['offers'] if not o['available']), 1)
        full = fetch_catalog(self.db)
        self.assertEqual({o['clinic_key'] for o in full['offers']}, {key})
        self.assertIsNone(fetch_clinic(self.db, 'unknown-clinic'))

    # 6. external resource (database) unavailable: scenario reports it, does not raise
    def test_6_database_unavailable(self):
        dead = psycopg2.connect(URL); dead.close()
        r = run_import_scenario(dead, self.good, self.sources)
        self.assertEqual((r['ok'], r['stage']), (False, 'import'))
        self.assertIn('Error', r['error'])

    # 7. HTTP layer: database failure -> 503 JSON, anonymous -> 401
    def test_7_http_database_failure(self):
        os.environ.setdefault('DATABASE_URL', 'postgresql://unused')
        spec = importlib.util.spec_from_file_location('msp_server_it', ROOT / 'server.py')
        server = importlib.util.module_from_spec(spec); spec.loader.exec_module(server)
        httpd = ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        base = 'http://127.0.0.1:%d' % httpd.server_port

        def get(path):
            try:
                with urllib.request.urlopen(base + path) as resp: return resp.status, json.load(resp)
            except urllib.error.HTTPError as e: return e.code, json.load(e)
        try:
            with patch.object(server.Handler, 'user', lambda self: (1, 'x')), \
                 patch.object(server, 'connection', side_effect=psycopg2.OperationalError('down')):
                status, body = get('/api/catalog')
                self.assertEqual(status, 503); self.assertIn('error', body)
            with patch.object(server.Handler, 'user', lambda self: None):
                self.assertEqual(get('/api/catalog')[0], 401)
                self.assertEqual(get('/api/clinic/x')[0], 401)
        finally:
            httpd.shutdown(); httpd.server_close()


if __name__ == '__main__':
    unittest.main()
