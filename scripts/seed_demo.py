"""Demo data for presentations: ONE clearly labelled fictional partner clinic with fictional doctors and free slots.

It never touches real clinics and never invents ratings or reviews (those come only from real users).
Safe to run repeatedly; the demo partner password is generated and shown only when the account is created.
  python scripts/seed_demo.py
"""
import secrets
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import partners
from db import connection, migrate
from server import password_hash

KEY = "demo-partner-clinic"
SERVICES = [("Терапевт консультациясы", "Консультации", 8000), ("Невролог консультациясы", "Консультации", 10000),
            ("Кардиолог консультациясы", "Консультации", 12000), ("Жалпы қан талдауы", "Анализы", 2500),
            ("Құрсақ қуысының УДЗ", "Диагностика", 9000), ("ЭКГ", "Диагностика", 4500)]
DOCTORS = [("Демо-терапевт (ойдан шығарылған)", "Терапевт", 12, "Көрсетілім үшін жасалған профиль."),
           ("Демо-невролог (ойдан шығарылған)", "Невролог", 8, "Көрсетілім үшін жасалған профиль."),
           ("Демо-кардиолог (ойдан шығарылған)", "Кардиолог", 15, "Көрсетілім үшін жасалған профиль.")]
TIMES = ["09:00", "09:30", "10:00", "10:30", "11:00", "14:00", "14:30", "15:00", "15:30", "16:00"]


def main():
    db = connection()
    migrate(db)
    with db, db.cursor() as cur:
        cur.execute("SELECT id FROM clinics WHERE source_key=%s", (KEY,))
        row = cur.fetchone()
        if row:
            clinic_id = row[0]
        else:
            cur.execute("""INSERT INTO clinics(source_key,name,city,address,phone,website,metadata_source_url,metadata_note,
                           is_partner,partner_since,is_demo,description,working_hours)
                           VALUES (%s,%s,'Астана','Көрсетілім үшін жасалған мекенжай','','https://example.com','https://example.com',
                           'ДЕМО: ойдан шығарылған клиника, нақты емес',true,now(),true,%s,'Дс–Сб 09:00–18:00') RETURNING id""",
                        (KEY, "Демо клиника «Алем» (оқу үлгісі)",
                         "Серіктес клиниканың кабинеті мен онлайн жазылу жұмысын көрсету үшін жасалған ойдан шығарылған клиника."))
            clinic_id = cur.fetchone()[0]
            cur.execute("""INSERT INTO import_sources(key,clinic_id,url,adapter,mode,policy,scope)
                           VALUES ('demo-partner',%s,'https://example.com','demo','manual','{"reason":"Демо деректер: ойдан шығарылған"}','demo')""", (clinic_id,))
            for i, (name, cat, price) in enumerate(SERVICES):
                cur.execute("INSERT INTO services(name,category) VALUES (%s,%s) ON CONFLICT (name) DO UPDATE SET name=EXCLUDED.name RETURNING id", (name, cat))
                sid = cur.fetchone()[0]
                cur.execute("""INSERT INTO offers(clinic_id,service_id,price_kzt,source_url,source_checked_at,available,import_source_key,
                               external_key,category,price_kind,note,evidence) VALUES (%s,%s,%s,'https://example.com',now(),true,'demo-partner',%s,%s,'exact',
                               'ДЕМО: бұл баға нақты емес','demo')""", (clinic_id, sid, price, f"demo-{i}", cat))
            for name, spec, years, bio in DOCTORS:
                cur.execute("INSERT INTO doctors(clinic_id,full_name,specialty,experience_years,bio) VALUES (%s,%s,%s,%s,%s)", (clinic_id, name, spec, years, bio))
        cur.execute("SELECT id FROM doctors WHERE clinic_id=%s ORDER BY id", (clinic_id,))
        doctor_ids = [r[0] for r in cur.fetchall()]
        cur.execute("SELECT 1 FROM users WHERE username='demo_partner'")
        if not cur.fetchone():
            password = secrets.token_urlsafe(12)
            cur.execute("INSERT INTO users(username,first_name,last_name,password_hash,role,clinic_id) VALUES ('demo_partner','Демо','Клиника',%s,'partner',%s)",
                        (password_hash(password), clinic_id))
            print(f"Демо серіктес аккаунты: demo_partner / {password}  (құпиясөз бір рет көрсетіледі)")
    added = 0
    today = datetime.now(partners.ALMATY).date()
    for d in range(1, 11):
        day = today + timedelta(days=d)
        if day.weekday() == 6:
            continue
        for did in doctor_ids:
            added += partners.add_slots(db, clinic_id, did, day.isoformat(), TIMES, 30)
    print(f"Демо клиника дайын: {KEY}; жаңа бос уақыттар: {added}")


if __name__ == "__main__":
    main()
