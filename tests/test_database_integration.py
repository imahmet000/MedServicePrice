"""Run only with MSP_TEST_DATABASE_URL against a dedicated test database.

A random schema is created and removed; existing application tables are never touched.
"""
import copy
import json
import os
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
import psycopg2
from psycopg2 import sql
from db import migrate
from parsers.refresh_sources import load_sources, register, start_run, import_batch, finish

@unittest.skipUnless(os.environ.get('MSP_TEST_DATABASE_URL'), 'Set MSP_TEST_DATABASE_URL to an isolated test database')
class DatabaseIntegrationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db=psycopg2.connect(os.environ['MSP_TEST_DATABASE_URL'])
        cls.schema='msp_test_'+uuid.uuid4().hex
        with cls.db, cls.db.cursor() as cur:
            cur.execute(sql.SQL('CREATE SCHEMA {}').format(sql.Identifier(cls.schema)))
            cur.execute(sql.SQL('SET search_path TO {}').format(sql.Identifier(cls.schema)))
        migrate(cls.db); migrate(cls.db)
    @classmethod
    def tearDownClass(cls):
        with cls.db, cls.db.cursor() as cur:
            cur.execute(sql.SQL('DROP SCHEMA {} CASCADE').format(sql.Identifier(cls.schema)))
        cls.db.close()
    def test_import_replay_partial_withdrawal_and_failed_batch(self):
        source=next(s for s in load_sources() if s['key']=='epifanov-almaty-consultations')
        batch=json.loads((Path(__file__).resolve().parents[1]/'data/reviewed/epifanov.json').read_text())
        clinic=register(self.db,source)
        self.assertEqual(import_batch(self.db,source,batch,clinic,start_run(self.db,source)),6)
        self.assertEqual(import_batch(self.db,source,batch,clinic,start_run(self.db,source)),0)
        with self.db, self.db.cursor() as cur:
            cur.execute('SELECT count(*) FROM offers'); self.assertEqual(cur.fetchone()[0],6)
        newer=copy.deepcopy(batch); newer['observed_at']=datetime.now(timezone.utc).isoformat(); newer['complete']=False; newer['rows']=newer['rows'][:1]; newer['withdrawn']=[batch['rows'][1]['key']]
        self.assertEqual(import_batch(self.db,source,newer,clinic,start_run(self.db,source)),1)
        with self.db, self.db.cursor() as cur:
            cur.execute('SELECT count(*),count(*) FILTER (WHERE available) FROM offers'); self.assertEqual(cur.fetchone(),(6,5))
        bad=copy.deepcopy(newer); bad['rows'][0]['price']=-1
        run=start_run(self.db,source)
        with self.assertRaises(ValueError): import_batch(self.db,source,bad,clinic,run)
        self.db.rollback(); finish(self.db,run,'failed','invalid price')
        with self.db, self.db.cursor() as cur:
            cur.execute('SELECT count(*),count(*) FILTER (WHERE available) FROM offers'); self.assertEqual(cur.fetchone(),(6,5))
            cur.execute("SELECT count(*) FROM import_runs WHERE status='failed'"); self.assertEqual(cur.fetchone()[0],1)
            cur.execute('SELECT count(*) FROM offer_history'); self.assertGreaterEqual(cur.fetchone()[0],2)
