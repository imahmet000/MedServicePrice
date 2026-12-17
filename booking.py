"""Online booking through the aggregator (patient side).

Interface (db is a psycopg2 connection):
    doctors_of(db, clinic_id)                      -> active doctors with rating
    free_slots(db, doctor_id, days=14)             -> bookable slots, soonest first
    book(db, user_id, slot_id, service, comment, phone) -> appointment dict
    mine(db, user_id)                              -> the user's appointments, newest visit first
    cancel(db, user_id, appointment_id)            -> True
Errors: ValueError (bad data / limit), LookupError (slot or appointment not found), Conflict (slot already taken).
A slot is taken with one atomic UPDATE, so two patients can never get the same time.
"""
import validators as v

MAX_LIVE = 5        # active future appointments per patient
MIN_LEAD = "30 minutes"


class Conflict(Exception):
    pass


def doctors_of(db, clinic_id, include_inactive=False):
    with db, db.cursor() as cur:
        cur.execute("""SELECT d.id,d.full_name,d.specialty,d.experience_years,d.bio,d.active,
                              round(avg(r.rating)::numeric,1),count(r.id)
                       FROM doctors d LEFT JOIN reviews r ON r.doctor_id=d.id
                       WHERE d.clinic_id=%s AND (d.active OR %s) GROUP BY d.id ORDER BY d.full_name""", (clinic_id, include_inactive))
        return [{"id": r[0], "name": r[1], "specialty": r[2], "experience": r[3], "bio": r[4], "active": r[5],
                 "rating": float(r[6]) if r[6] is not None else None, "reviews": r[7]} for r in cur.fetchall()]


def free_slots(db, doctor_id, days=14):
    v.positive_int(doctor_id, "Дәрігер")
    with db, db.cursor() as cur:
        cur.execute("""SELECT s.id,s.starts_at,s.duration_min FROM slots s
                       JOIN doctors d ON d.id=s.doctor_id JOIN clinics c ON c.id=d.clinic_id
                       WHERE s.doctor_id=%s AND d.active AND c.is_partner AND NOT s.booked
                         AND s.starts_at > now() + %s::interval AND s.starts_at < now() + make_interval(days => %s)
                       ORDER BY s.starts_at""", (doctor_id, MIN_LEAD, days))
        return [{"id": r[0], "starts_at": r[1].isoformat(), "duration": r[2]} for r in cur.fetchall()]


def book(db, user_id, slot_id, service, comment, phone):
    v.positive_int(slot_id, "Уақыт")
    service = v.text(service, "Қызмет", 0, 200)
    comment = v.text(comment, "Түсініктеме", 0, 500, multiline=True)
    phone = v.phone(phone)
    with db, db.cursor() as cur:
        cur.execute("SELECT first_name,last_name,username FROM users WHERE id=%s", (user_id,))
        u = cur.fetchone()
        name = " ".join(x for x in (u[0], u[1]) if x) or u[2]
        cur.execute("""SELECT count(*) FROM appointments a JOIN slots s ON s.id=a.slot_id
                       WHERE a.user_id=%s AND a.status IN ('pending','confirmed') AND s.starts_at>now()""", (user_id,))
        if cur.fetchone()[0] >= MAX_LIVE:
            raise ValueError(f"Бір уақытта {MAX_LIVE}-тен артық белсенді жазылым болмайды")
        # the atomic claim: only one concurrent request can flip booked from false to true
        cur.execute("""UPDATE slots s SET booked=true FROM doctors d, clinics c
                       WHERE s.id=%s AND NOT s.booked AND s.starts_at > now() + %s::interval
                         AND d.id=s.doctor_id AND d.active AND c.id=d.clinic_id AND c.is_partner
                       RETURNING s.doctor_id, d.clinic_id, s.starts_at""", (slot_id, MIN_LEAD))
        row = cur.fetchone()
        if not row:
            cur.execute("SELECT 1 FROM slots WHERE id=%s", (slot_id,))
            if not cur.fetchone():
                raise LookupError("Уақыт табылмады")
            raise Conflict("Бұл уақытты басқа адам алып қойды. Басқа уақытты таңдаңыз")
        doctor_id, clinic_id, starts_at = row
        cur.execute("""SELECT 1 FROM appointments a JOIN slots s ON s.id=a.slot_id
                       WHERE a.user_id=%s AND a.status IN ('pending','confirmed') AND s.starts_at=%s""", (user_id, starts_at))
        if cur.fetchone():
            raise Conflict("Бұл уақытқа сізде басқа жазылым бар")
        cur.execute("""INSERT INTO appointments(user_id,clinic_id,doctor_id,slot_id,service,patient_name,patient_phone,comment)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id,status""",
                    (user_id, clinic_id, doctor_id, slot_id, service, name, phone, comment))
        aid, status = cur.fetchone()
    return {"id": aid, "status": status, "starts_at": starts_at.isoformat()}


def mine(db, user_id):
    with db, db.cursor() as cur:
        cur.execute("""SELECT a.id,a.status,s.starts_at,s.duration_min,c.name,c.source_key,c.address,c.phone,
                              d.full_name,d.specialty,a.service,a.comment,s.starts_at>now()
                       FROM appointments a JOIN slots s ON s.id=a.slot_id JOIN clinics c ON c.id=a.clinic_id
                       JOIN doctors d ON d.id=a.doctor_id WHERE a.user_id=%s ORDER BY s.starts_at DESC LIMIT 100""", (user_id,))
        return [{"id": r[0], "status": r[1], "starts_at": r[2].isoformat(), "duration": r[3], "clinic": r[4],
                 "clinic_key": r[5], "address": r[6], "phone": r[7], "doctor": r[8], "specialty": r[9],
                 "service": r[10], "comment": r[11], "upcoming": r[12]} for r in cur.fetchall()]


def cancel(db, user_id, appointment_id):
    v.positive_int(appointment_id, "Жазылым")
    with db, db.cursor() as cur:
        cur.execute("""UPDATE appointments SET status='cancelled' WHERE id=%s AND user_id=%s AND status IN ('pending','confirmed')
                       RETURNING slot_id""", (appointment_id, user_id))
        row = cur.fetchone()
        if not row:
            raise LookupError("Белсенді жазылым табылмады")
        cur.execute("UPDATE slots SET booked=false WHERE id=%s", (row[0],))
    return True
