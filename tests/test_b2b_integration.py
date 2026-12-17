"""Practice 11: reviews, booking, partner cabinet and applications on real PostgreSQL.

Run: .venv/bin/python scripts/test_database.py   (temporary database, dropped afterwards)
"""
import os
import threading
import unittest
import uuid
from datetime import datetime, timedelta
from pathlib import Path

import psycopg2
from psycopg2 import sql

import booking
import partners
import reviews
from catalog import fetch_catalog, fetch_clinic
from db import migrate
from parsers.refresh_sources import load_sources
from pipeline import run_import_scenario

ROOT = Path(__file__).resolve().parents[1]
URL = os.environ.get('MSP_TEST_DATABASE_URL')


@unittest.skipUnless(URL, 'Set MSP_TEST_DATABASE_URL (use scripts/test_database.py)')
class B2BTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema = 'msp_b2b_' + uuid.uuid4().hex
        cls.db = psycopg2.connect(URL)
        with cls.db, cls.db.cursor() as cur:
            cur.execute(sql.SQL('CREATE SCHEMA {}').format(sql.Identifier(cls.schema)))
            cur.execute(sql.SQL('SET search_path TO {}').format(sql.Identifier(cls.schema)))
        migrate(cls.db)
        result = run_import_scenario(cls.db, ROOT / 'data/reviewed/epifanov.json', load_sources())
        assert result['ok'], result
        with cls.db, cls.db.cursor() as cur:
            cur.execute('SELECT id,source_key FROM clinics WHERE metadata_source_url IS NOT NULL ORDER BY id LIMIT 2')
            (cls.clinic_a, cls.key_a), = cur.fetchall()[:1]
            cur.execute("INSERT INTO clinics(source_key,name,city,website,metadata_source_url,is_partner) VALUES ('other','Other','Astana','https://example.com','https://example.com',false) RETURNING id")
            cls.other = cur.fetchone()[0]
            cur.execute('UPDATE clinics SET is_partner=true WHERE id=%s', (cls.clinic_a,))

    @classmethod
    def tearDownClass(cls):
        cls.db.rollback()
        with cls.db, cls.db.cursor() as cur:
            cur.execute(sql.SQL('DROP SCHEMA {} CASCADE').format(sql.Identifier(cls.schema)))
        cls.db.close()

    def user(self, role='patient', clinic=None):
        with self.db, self.db.cursor() as cur:
            cur.execute("INSERT INTO users(username,first_name,last_name,password_hash,role,clinic_id) VALUES (%s,'Аян','Серік','x',%s,%s) RETURNING id",
                        ('u' + uuid.uuid4().hex[:10], role, clinic))
            return cur.fetchone()[0]

    def doctor(self, clinic=None):
        return partners.add_doctor(self.db, clinic or self.clinic_a, {'full_name': 'Тест Дәрігер Бір', 'specialty': 'Терапевт', 'experience_years': 5})

    def slot(self, doctor, hours=48):
        when = (datetime.now(partners.ALMATY) + timedelta(hours=hours)).replace(minute=0, second=0, microsecond=0)
        with self.db, self.db.cursor() as cur:
            cur.execute('INSERT INTO slots(doctor_id,starts_at) VALUES (%s,%s) RETURNING id', (doctor, when))
            return cur.fetchone()[0]

    # ---- reviews
    def test_review_create_update_average(self):
        u1, u2 = self.user(), self.user()
        self.assertTrue(reviews.save(self.db, u1, self.key_a, None, 5, 'Жақсы')['created'])
        self.assertFalse(reviews.save(self.db, u1, self.key_a, None, 3, 'Орташа')['created'])  # same user updates, not duplicates
        reviews.save(self.db, u2, self.key_a, None, 4, '')
        data = fetch_clinic(self.db, self.key_a, u1)
        self.assertEqual(data['clinic']['reviews'], 2)
        self.assertEqual(data['clinic']['rating'], 3.5)
        mine = [r for r in data['reviews'] if r['mine']]
        self.assertEqual((len(mine), mine[0]['rating'], mine[0]['comment']), (1, 3, 'Орташа'))
        self.assertTrue(reviews.delete(self.db, u1, self.key_a, None))
        self.assertEqual(fetch_clinic(self.db, self.key_a)['clinic']['reviews'], 1)

    def test_review_rejects_bad_input(self):
        u = self.user()
        for bad in (0, 6, True, 4.5, '5', None):
            with self.assertRaises(ValueError, msg=repr(bad)):
                reviews.save(self.db, u, self.key_a, None, bad, '')
        with self.assertRaises(ValueError):
            reviews.save(self.db, u, self.key_a, None, 5, 'x' * 801)
        with self.assertRaises(ValueError):
            reviews.save(self.db, u, self.key_a, None, 5, 'a\x00b')
        with self.assertRaises(LookupError):
            reviews.save(self.db, u, 'no-such-clinic', None, 5, '')
        with self.assertRaises(LookupError):
            reviews.save(self.db, u, self.key_a, 999999, 5, '')

    def test_partner_cannot_review_own_clinic_and_doctor_rating_is_separate(self):
        p = self.user('partner', self.clinic_a)
        with self.assertRaises(ValueError):
            reviews.save(self.db, p, self.key_a, None, 5, '')
        d, u = self.doctor(), self.user()
        reviews.save(self.db, u, self.key_a, d, 2, '')
        doc = [x for x in booking.doctors_of(self.db, self.clinic_a) if x['id'] == d][0]
        self.assertEqual((doc['rating'], doc['reviews']), (2.0, 1))
        with self.assertRaises(LookupError):  # a doctor of another clinic cannot be reviewed through this clinic
            reviews.save(self.db, u, self.key_a, self.doctor(self.other), 5, '')

    # ---- booking
    def test_book_and_cancel_frees_slot(self):
        d, u1, u2 = self.doctor(), self.user(), self.user()
        s = self.slot(d)
        r = booking.book(self.db, u1, s, 'ЭКГ', '', '+7 777 123 45 67')
        self.assertEqual(r['status'], 'pending')
        with self.assertRaises(booking.Conflict):
            booking.book(self.db, u2, s, '', '', '+7 777 123 45 67')
        self.assertEqual(len(booking.mine(self.db, u1)), 1)
        booking.cancel(self.db, u1, r['id'])
        self.assertTrue(booking.book(self.db, u2, s, '', '', '+7 777 123 45 67')['id'])

    def test_concurrent_booking_only_one_wins(self):
        d = self.doctor(); s = self.slot(d)
        users = [self.user() for _ in range(6)]
        results, lock = [], threading.Lock()

        def go(uid):
            conn = psycopg2.connect(URL)
            with conn.cursor() as cur:
                cur.execute(sql.SQL('SET search_path TO {}').format(sql.Identifier(self.schema)))
            conn.commit()
            try:
                booking.book(conn, uid, s, '', '', '+7 777 123 45 67'); out = 'ok'
            except booking.Conflict:
                out = 'conflict'
            finally:
                conn.close()
            with lock: results.append(out)
        threads = [threading.Thread(target=go, args=(u,)) for u in users]
        [t.start() for t in threads]; [t.join() for t in threads]
        self.assertEqual(sorted(results), ['conflict'] * 5 + ['ok'])

    def test_booking_validation_and_limits(self):
        d, u = self.doctor(), self.user()
        with self.assertRaises(ValueError):
            booking.book(self.db, u, self.slot(d), '', '', '12')            # junk phone
        with self.assertRaises(ValueError):
            booking.book(self.db, u, True, '', '', '+7 777 123 45 67')       # bool is not an id
        with self.assertRaises(LookupError):
            booking.book(self.db, u, 999999, '', '', '+7 777 123 45 67')
        past = self.slot(d, hours=-5)
        with self.assertRaises(Exception):                                   # past slot: never bookable
            booking.book(self.db, u, past, '', '', '+7 777 123 45 67')
        for i in range(booking.MAX_LIVE):
            booking.book(self.db, u, self.slot(d, hours=100 + i), '', '', '+7 777 123 45 67')
        with self.assertRaises(ValueError):
            booking.book(self.db, u, self.slot(d, hours=200), '', '', '+7 777 123 45 67')

    def test_non_partner_clinic_not_bookable(self):
        d = self.doctor(self.other); s = self.slot(d)
        self.assertEqual(booking.free_slots(self.db, d), [])
        with self.assertRaises(Exception):
            booking.book(self.db, self.user(), s, '', '', '+7 777 123 45 67')

    def test_cannot_cancel_foreign_appointment(self):
        d, u1, u2 = self.doctor(), self.user(), self.user()
        r = booking.book(self.db, u1, self.slot(d), '', '', '+7 777 123 45 67')
        with self.assertRaises(LookupError):
            booking.cancel(self.db, u2, r['id'])

    # ---- partner cabinet
    def test_partner_access_and_isolation(self):
        with self.assertRaises(PermissionError):
            partners.clinic_of(self.db, self.user())                         # patient
        with self.assertRaises(PermissionError):
            partners.clinic_of(self.db, self.user('partner', self.other))    # clinic is not a partner
        p = self.user('partner', self.clinic_a)
        self.assertEqual(partners.clinic_of(self.db, p), self.clinic_a)
        foreign = self.doctor(self.other)
        with self.assertRaises(LookupError):
            partners.set_doctor_active(self.db, self.clinic_a, foreign, False)
        with self.assertRaises(LookupError):
            partners.add_slots(self.db, self.clinic_a, foreign, (datetime.now(partners.ALMATY) + timedelta(days=1)).date().isoformat(), ['10:00'])

    def test_partner_status_flow_and_slot_release(self):
        d, u = self.doctor(), self.user()
        r = booking.book(self.db, u, self.slot(d), '', '', '+7 777 123 45 67')
        partners.set_status(self.db, self.clinic_a, r['id'], 'confirmed')
        with self.assertRaises(ValueError):
            partners.set_status(self.db, self.clinic_a, r['id'], 'pending')
        with self.assertRaises(LookupError):
            partners.set_status(self.db, self.other, r['id'], 'cancelled')   # another clinic cannot touch it
        partners.set_status(self.db, self.clinic_a, r['id'], 'cancelled')
        with self.assertRaises(ValueError):
            partners.set_status(self.db, self.clinic_a, r['id'], 'completed')
        ov = partners.overview(self.db, self.clinic_a)
        self.assertTrue(all(not s['booked'] for s in ov['slots'] if s['doctor_id'] == d))

    def test_add_slots_validation_and_idempotence(self):
        d = self.doctor(); day = (datetime.now(partners.ALMATY) + timedelta(days=3)).date().isoformat()
        self.assertEqual(partners.add_slots(self.db, self.clinic_a, d, day, ['09:00', '09:30', '09:00']), 2)
        self.assertEqual(partners.add_slots(self.db, self.clinic_a, d, day, ['09:00']), 0)
        for bad in ([], ['25:00'], ['9:00'], 'x', [1]):
            with self.assertRaises(ValueError, msg=repr(bad)):
                partners.add_slots(self.db, self.clinic_a, d, day, bad)
        with self.assertRaises(ValueError):
            partners.add_slots(self.db, self.clinic_a, d, '2001-01-01', ['09:00'])
        slot = [s for s in partners.overview(self.db, self.clinic_a)['slots'] if s['doctor_id'] == d][0]
        self.assertTrue(partners.remove_slot(self.db, self.clinic_a, slot['id']))

    def test_doctor_validation(self):
        for bad in ({'full_name': 'a', 'specialty': 'Терапевт'}, {'full_name': 'Тест Дәрігер', 'specialty': ''},
                    {'full_name': 'Тест Дәрігер', 'specialty': 'Терапевт', 'experience_years': -1},
                    {'full_name': 'Тест Дәрігер', 'specialty': 'Терапевт', 'experience_years': True}, 'x'):
            with self.assertRaises(ValueError, msg=repr(bad)):
                partners.add_doctor(self.db, self.clinic_a, bad)

    # ---- applications
    def test_application_validation_and_duplicates(self):
        ok = {'clinic_name': 'Клиника А', 'city': 'Астана', 'contact_name': 'Аман', 'phone': '+7 777 123 45 67', 'email': 'a@b.kz'}
        self.assertTrue(partners.apply(self.db, ok))
        with self.assertRaises(ValueError):
            partners.apply(self.db, ok)                                        # duplicate of a pending application
        for k, v in (('phone', '123'), ('email', 'nope'), ('clinic_name', ''), ('city', 'a\x00b')):
            with self.assertRaises(ValueError, msg=k):
                partners.apply(self.db, {**ok, 'clinic_name': 'Клиника Б', k: v})

    # ---- catalog
    def test_catalog_exposes_partner_rating_fields(self):
        c = {x['key']: x for x in fetch_catalog(self.db)['clinics']}[self.key_a]
        self.assertTrue(c['partner'])
        self.assertIn('rating', c); self.assertIn('doctors', c)


if __name__ == '__main__':
    unittest.main()
