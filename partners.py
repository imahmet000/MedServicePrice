"""B2B: clinic applications and the partner cabinet (doctors, schedule, incoming appointments).

Interface (db is a psycopg2 connection):
    apply(db, data)                          -> application id         (public form)
    clinic_of(db, user_id)                   -> clinic id, or PermissionError for a non-partner account
    overview(db, clinic_id)                  -> clinic, doctors, upcoming slots, appointments
    add_doctor(db, clinic_id, data)          -> doctor id
    set_doctor_active(db, clinic_id, doctor_id, active) -> True
    add_slots(db, clinic_id, doctor_id, day, times, duration) -> number of new slots
    remove_slot(db, clinic_id, slot_id)      -> True (free slots only)
    set_status(db, clinic_id, appointment_id, status) -> True
Every function that takes clinic_id touches only that clinic's rows: a partner can never reach another clinic.
Errors: ValueError, LookupError, PermissionError; psycopg2.Error propagates.
"""
import re
from datetime import date, datetime, timedelta, timezone

import validators as v

ALMATY = timezone(timedelta(hours=5))          # Kazakhstan: UTC+5, no daylight saving
MAX_NEW_APPLICATIONS = 200                      # simple guard against form spam
TRANSITIONS = {"pending": {"confirmed", "cancelled"}, "confirmed": {"completed", "cancelled"}}


def apply(db, data):
    if not isinstance(data, dict):
        raise ValueError("Сұрау пішімі қате")
    row = (v.text(data.get("clinic_name"), "Клиника атауы", 2, 120), v.text(data.get("city"), "Қала", 2, 60),
           v.text(data.get("contact_name"), "Байланыс тұлғасы", 2, 80), v.phone(data.get("phone")),
           v.email(data.get("email")), v.text(data.get("message"), "Хабарлама", 0, 800, multiline=True))
    with db, db.cursor() as cur:
        cur.execute("SELECT count(*) FROM partner_applications WHERE status='new'")
        if cur.fetchone()[0] >= MAX_NEW_APPLICATIONS:
            raise ValueError("Өтінімдер тізімі уақытша толы. Кейінірек қайталаңыз")
        cur.execute("SELECT 1 FROM partner_applications WHERE status='new' AND lower(email)=lower(%s) AND lower(clinic_name)=lower(%s)", (row[4], row[0]))
        if cur.fetchone():
            raise ValueError("Бұл клиника үшін өтінім бұрын жіберілген. Біз сізбен байланысамыз")
        cur.execute("""INSERT INTO partner_applications(clinic_name,city,contact_name,phone,email,message)
                       VALUES (%s,%s,%s,%s,%s,%s) RETURNING id""", row)
        return cur.fetchone()[0]


def clinic_of(db, user_id):
    with db, db.cursor() as cur:
        cur.execute("SELECT u.role,u.clinic_id FROM users u JOIN clinics c ON c.id=u.clinic_id WHERE u.id=%s AND c.is_partner", (user_id,))
        row = cur.fetchone()
    if not row or row[0] != "partner":
        raise PermissionError("Бұл бөлім тек серіктес клиникаларға арналған")
    return row[1]


def overview(db, clinic_id):
    import booking
    with db, db.cursor() as cur:
        cur.execute("SELECT source_key,name,city,address,phone,website,description,working_hours,is_demo FROM clinics WHERE id=%s", (clinic_id,))
        c = cur.fetchone()
        cur.execute("""SELECT s.id,s.doctor_id,s.starts_at,s.duration_min,s.booked FROM slots s JOIN doctors d ON d.id=s.doctor_id
                       WHERE d.clinic_id=%s AND s.starts_at>now() ORDER BY s.starts_at LIMIT 400""", (clinic_id,))
        slots = [{"id": r[0], "doctor_id": r[1], "starts_at": r[2].isoformat(), "duration": r[3], "booked": r[4]} for r in cur.fetchall()]
        cur.execute("""SELECT a.id,a.status,s.starts_at,a.patient_name,a.patient_phone,a.service,a.comment,d.full_name,a.created_at
                       FROM appointments a JOIN slots s ON s.id=a.slot_id JOIN doctors d ON d.id=a.doctor_id
                       WHERE a.clinic_id=%s ORDER BY (s.starts_at>now()) DESC,
                             CASE WHEN s.starts_at>now() THEN s.starts_at END ASC, s.starts_at DESC LIMIT 200""", (clinic_id,))
        appts = [{"id": r[0], "status": r[1], "starts_at": r[2].isoformat(), "patient": r[3], "phone": r[4], "service": r[5],
                  "comment": r[6], "doctor": r[7], "created_at": r[8].isoformat()} for r in cur.fetchall()]
    return {"clinic": {"key": c[0], "name": c[1], "city": c[2], "address": c[3], "phone": c[4], "website": c[5],
                       "description": c[6], "working_hours": c[7], "is_demo": c[8]},
            "doctors": booking.doctors_of(db, clinic_id, include_inactive=True), "slots": slots, "appointments": appts}


def add_doctor(db, clinic_id, data):
    if not isinstance(data, dict):
        raise ValueError("Сұрау пішімі қате")
    name = v.text(data.get("full_name"), "Аты-жөні", 5, 100)
    specialty = v.text(data.get("specialty"), "Мамандығы", 3, 100)
    years = data.get("experience_years", 0)
    if type(years) is not int or not 0 <= years <= 70:
        raise ValueError("Тәжірибе 0-ден 70 жылға дейін болуы керек")
    bio = v.text(data.get("bio"), "Сипаттама", 0, 500, multiline=True)
    with db, db.cursor() as cur:
        cur.execute("SELECT count(*) FROM doctors WHERE clinic_id=%s", (clinic_id,))
        if cur.fetchone()[0] >= 100:
            raise ValueError("Дәрігерлер саны шегіне жетті (100)")
        cur.execute("INSERT INTO doctors(clinic_id,full_name,specialty,experience_years,bio) VALUES (%s,%s,%s,%s,%s) RETURNING id",
                    (clinic_id, name, specialty, years, bio))
        return cur.fetchone()[0]


def set_doctor_active(db, clinic_id, doctor_id, active):
    v.positive_int(doctor_id, "Дәрігер")
    if type(active) is not bool:
        raise ValueError("Күй жарамсыз")
    with db, db.cursor() as cur:
        cur.execute("UPDATE doctors SET active=%s WHERE id=%s AND clinic_id=%s", (active, doctor_id, clinic_id))
        if cur.rowcount != 1:
            raise LookupError("Дәрігер табылмады")
    return True


def add_slots(db, clinic_id, doctor_id, day, times, duration=30):
    v.positive_int(doctor_id, "Дәрігер")
    if type(duration) is not int or not 10 <= duration <= 240:
        raise ValueError("Қабылдау ұзақтығы 10–240 минут")
    try:
        d = date.fromisoformat(day) if isinstance(day, str) else None
    except ValueError:
        d = None
    today = datetime.now(ALMATY).date()
    if d is None or d < today or d > today + timedelta(days=60):
        raise ValueError("Күн бүгіннен бастап 60 күн ішінде болуы керек")
    if not isinstance(times, list) or not 1 <= len(times) <= 24:
        raise ValueError("Уақыттар саны 1-ден 24-ке дейін")
    stamps = []
    for t in times:
        if not isinstance(t, str) or not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", t):
            raise ValueError("Уақыт пішімі ЧЧ:ММ")
        stamps.append(datetime.combine(d, datetime.strptime(t, "%H:%M").time(), tzinfo=ALMATY))
    with db, db.cursor() as cur:
        cur.execute("SELECT 1 FROM doctors WHERE id=%s AND clinic_id=%s", (doctor_id, clinic_id))
        if not cur.fetchone():
            raise LookupError("Дәрігер табылмады")
        added = 0
        for stamp in sorted(set(stamps)):
            cur.execute("INSERT INTO slots(doctor_id,starts_at,duration_min) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING", (doctor_id, stamp, duration))
            added += cur.rowcount
    return added


def remove_slot(db, clinic_id, slot_id):
    v.positive_int(slot_id, "Уақыт")
    with db, db.cursor() as cur:
        cur.execute("""DELETE FROM slots s USING doctors d WHERE s.id=%s AND d.id=s.doctor_id AND d.clinic_id=%s AND NOT s.booked""", (slot_id, clinic_id))
        if cur.rowcount != 1:
            raise LookupError("Бос уақыт табылмады (брондалған уақытты жазылымды болдырмау арқылы босатыңыз)")
    return True


def set_status(db, clinic_id, appointment_id, status):
    v.positive_int(appointment_id, "Жазылым")
    if status not in {"confirmed", "cancelled", "completed"}:
        raise ValueError("Күй жарамсыз")
    with db, db.cursor() as cur:
        cur.execute("SELECT status,slot_id FROM appointments WHERE id=%s AND clinic_id=%s FOR UPDATE", (appointment_id, clinic_id))
        row = cur.fetchone()
        if not row:
            raise LookupError("Жазылым табылмады")
        if status not in TRANSITIONS.get(row[0], set()):
            raise ValueError("Бұл күйге өту мүмкін емес")
        cur.execute("UPDATE appointments SET status=%s WHERE id=%s", (status, appointment_id))
        if status == "cancelled":
            cur.execute("UPDATE slots SET booked=false WHERE id=%s", (row[1],))
    return True
