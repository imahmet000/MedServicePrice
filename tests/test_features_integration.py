"""Practice 9: favourites (module + HTTP API) on real PostgreSQL, plus a regression check of the core scenario.

Run: .venv/bin/python scripts/test_database.py   (temporary database, dropped afterwards)
"""
import importlib.util
import json
import os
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

import favorites
from catalog import fetch_catalog
from db import migrate
from parsers.refresh_sources import load_sources
from pipeline import run_import_scenario

ROOT = Path(__file__).resolve().parents[1]
URL = os.environ.get('MSP_TEST_DATABASE_URL')


@unittest.skipUnless(URL, 'Set MSP_TEST_DATABASE_URL (use scripts/test_database.py)')
class FavoritesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema = 'msp_fav_' + uuid.uuid4().hex
        cls.db = psycopg2.connect(URL)
        with cls.db, cls.db.cursor() as cur:
            cur.execute(sql.SQL('CREATE SCHEMA {}').format(sql.Identifier(cls.schema)))
            cur.execute(sql.SQL('SET search_path TO {}').format(sql.Identifier(cls.schema)))
        migrate(cls.db)
        cls.sources = load_sources()
        cls.batch_file = ROOT / 'data/reviewed/epifanov.json'
        result = run_import_scenario(cls.db, cls.batch_file, cls.sources)
        assert result['ok'], result
        with cls.db, cls.db.cursor() as cur:
            cur.execute('SELECT id FROM offers ORDER BY id')
            cls.offers = [r[0] for r in cur.fetchall()]

    @classmethod
    def tearDownClass(cls):
        cls.db.rollback()
        with cls.db, cls.db.cursor() as cur:
            cur.execute(sql.SQL('DROP SCHEMA {} CASCADE').format(sql.Identifier(cls.schema)))
        cls.db.close()

    def new_user(self):
        with self.db, self.db.cursor() as cur:
            cur.execute("INSERT INTO users(username,password_hash) VALUES (%s,'x') RETURNING id", ('u' + uuid.uuid4().hex[:10],))
            return cur.fetchone()[0]

    # 1. new feature, correct data
    def test_1_add_and_list(self):
        u = self.new_user()
        self.assertTrue(favorites.add(self.db, u, self.offers[0]))
        self.assertEqual(favorites.list_ids(self.db, u), [self.offers[0]])

    # 2. repeated click must not duplicate
    def test_2_add_twice_is_idempotent(self):
        u = self.new_user()
        self.assertTrue(favorites.add(self.db, u, self.offers[0]))
        self.assertFalse(favorites.add(self.db, u, self.offers[0]))
        self.assertEqual(len(favorites.list_ids(self.db, u)), 1)

    # 3. wrong and empty data
    def test_3_bad_input_is_rejected(self):
        u = self.new_user()
        for bad in ('1', 1.5, True, 0, -5, None, [1]):
            with self.assertRaises(ValueError, msg=repr(bad)):
                favorites.add(self.db, u, bad)
        with self.assertRaises(LookupError):
            favorites.add(self.db, u, 10 ** 9)
        self.assertEqual(favorites.list_ids(self.db, u), [])
        with patch.object(favorites, 'LIMIT', 1):
            favorites.add(self.db, u, self.offers[0])
            with self.assertRaises(ValueError):
                favorites.add(self.db, u, self.offers[1])

    # 4. save and read back, remove
    def test_4_remove_and_reread(self):
        u = self.new_user()
        for o in self.offers[:3]: favorites.add(self.db, u, o)
        self.assertEqual(sorted(favorites.list_ids(self.db, u)), sorted(self.offers[:3]))
        self.assertTrue(favorites.remove(self.db, u, self.offers[1]))
        self.assertFalse(favorites.remove(self.db, u, self.offers[1]))
        self.assertEqual(sorted(favorites.list_ids(self.db, u)), sorted([self.offers[0], self.offers[2]]))

    # 5. users do not see each other's lists; deleting a user removes only the links
    def test_5_isolation_and_cascade(self):
        a, b = self.new_user(), self.new_user()
        favorites.add(self.db, a, self.offers[0])
        self.assertEqual(favorites.list_ids(self.db, b), [])
        with self.db, self.db.cursor() as cur:
            cur.execute('DELETE FROM users WHERE id=%s', (a,))
            cur.execute('SELECT count(*) FROM favorites WHERE user_id=%s', (a,)); self.assertEqual(cur.fetchone()[0], 0)
            cur.execute('SELECT count(*) FROM offers'); self.assertEqual(cur.fetchone()[0], len(self.offers))

    # 6. HTTP layer
    def test_6_http_api(self):
        os.environ.setdefault('DATABASE_URL', 'postgresql://unused')
        spec = importlib.util.spec_from_file_location('msp_server_fav', ROOT / 'server.py')
        server = importlib.util.module_from_spec(spec); spec.loader.exec_module(server)
        httpd = ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        base = 'http://127.0.0.1:%d' % httpd.server_port
        uid = self.new_user()
        factory = lambda: psycopg2.connect(URL, options='-c search_path=' + self.schema)

        def call(path, body=None):
            data = None if body is None else (body if isinstance(body, bytes) else json.dumps(body).encode())
            req = urllib.request.Request(base + path, data=data, method='POST' if data is not None else 'GET',
                                         headers={'Content-Type': 'application/json'})
            try:
                with urllib.request.urlopen(req) as r: return r.status, json.load(r)
            except urllib.error.HTTPError as e: return e.code, json.load(e)
        try:
            with patch.object(server.Handler, 'user', lambda self: None):
                self.assertEqual(call('/api/favorites')[0], 401)
                self.assertEqual(call('/api/favorites/add', {'offer_id': self.offers[0]})[0], 401)
            with patch.object(server.Handler, 'user', lambda self: (uid, 'x')), patch.object(server, 'connection', factory):
                o = self.offers[0]
                self.assertEqual(call('/api/favorites/add', {'offer_id': o}), (200, {'ok': True, 'changed': True}))
                self.assertEqual(call('/api/favorites/add', {'offer_id': o}), (200, {'ok': True, 'changed': False}))
                self.assertEqual(call('/api/favorites'), (200, {'ids': [o]}))
                self.assertEqual(call('/api/favorites/add', b'{broken')[0], 400)
                self.assertEqual(call('/api/favorites/add', {'offer_id': 'abc'})[0], 400)
                self.assertEqual(call('/api/favorites/add', {})[0], 400)
                self.assertEqual(call('/api/favorites/add', {'offer_id': 10 ** 9})[0], 404)
                self.assertEqual(call('/api/favorites/remove', {'offer_id': o}), (200, {'ok': True, 'changed': True}))
                self.assertEqual(call('/api/favorites'), (200, {'ids': []}))
            with patch.object(server.Handler, 'user', lambda self: (uid, 'x')), \
                 patch.object(server, 'connection', side_effect=psycopg2.OperationalError('down')):
                self.assertEqual(call('/api/favorites')[0], 503)
                self.assertEqual(call('/api/favorites/add', {'offer_id': 1})[0], 503)
        finally:
            httpd.shutdown(); httpd.server_close()

    # 7. the core scenario is not broken by the new table and code
    def test_7_core_scenario_still_works(self):
        again = run_import_scenario(self.db, self.batch_file, self.sources)
        self.assertTrue(again['ok'], again)
        data = fetch_catalog(self.db)
        self.assertEqual(len(data['offers']), len(self.offers))
        self.assertIn('id', data['offers'][0])


if __name__ == '__main__':
    unittest.main()
