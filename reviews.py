"""Ratings and reviews for clinics and doctors.

Interface (db is a psycopg2 connection, ids are positive ints):
    save(db, user_id, clinic_key, doctor_id|None, rating 1..5, comment) -> {"created": bool}
    delete(db, user_id, clinic_key, doctor_id|None)                     -> bool
    for_clinic(db, clinic_id, user_id=None, limit=50)                   -> list of review dicts
Errors: ValueError (bad data / own clinic), LookupError (unknown clinic or doctor), psycopg2.Error propagates.
One review per user and target (the clinic itself or one doctor); sending again updates it.
"""
import validators as v

MAX_COMMENT = 800


def _rating(value):
    if type(value) is not int or not 1 <= value <= 5:  # bool and floats are rejected
        raise ValueError("Баға 1-ден 5-ке дейін бүтін сан болуы керек")
    return value


def _target(cur, user_id, clinic_key, doctor_id):
    v.text(clinic_key, "Клиника", 1, 120)
    cur.execute("SELECT id FROM clinics WHERE source_key=%s AND metadata_source_url IS NOT NULL", (clinic_key,))
    row = cur.fetchone()
    if not row:
        raise LookupError("Клиника табылмады")
    clinic_id = row[0]
    if doctor_id is not None:
        v.positive_int(doctor_id, "Дәрігер")
        cur.execute("SELECT 1 FROM doctors WHERE id=%s AND clinic_id=%s", (doctor_id, clinic_id))
        if not cur.fetchone():
            raise LookupError("Дәрігер табылмады")
    cur.execute("SELECT clinic_id FROM users WHERE id=%s", (user_id,))
    own = cur.fetchone()
    if own and own[0] == clinic_id:
        raise ValueError("Өз клиникаңызға пікір қалдыруға болмайды")
    return clinic_id


def save(db, user_id, clinic_key, doctor_id, rating, comment):
    rating = _rating(rating)
    comment = v.text(comment, "Пікір", 0, MAX_COMMENT, multiline=True)
    with db, db.cursor() as cur:
        clinic_id = _target(cur, user_id, clinic_key, doctor_id)
        cur.execute("""INSERT INTO reviews(user_id,clinic_id,doctor_id,rating,comment) VALUES (%s,%s,%s,%s,%s)
                       ON CONFLICT (user_id, clinic_id, (COALESCE(doctor_id, 0)))
                       DO UPDATE SET rating=EXCLUDED.rating, comment=EXCLUDED.comment, updated_at=now()
                       RETURNING (xmax = 0)""", (user_id, clinic_id, doctor_id, rating, comment))
        return {"created": bool(cur.fetchone()[0])}


def delete(db, user_id, clinic_key, doctor_id):
    with db, db.cursor() as cur:
        clinic_id = _target(cur, user_id, clinic_key, doctor_id)
        cur.execute("DELETE FROM reviews WHERE user_id=%s AND clinic_id=%s AND COALESCE(doctor_id,0)=COALESCE(%s,0)",
                    (user_id, clinic_id, doctor_id))
        return cur.rowcount == 1


def for_clinic(db, clinic_id, user_id=None, limit=50):
    """Newest first. Authors are shown as «Name L.» so that last names stay private."""
    with db, db.cursor() as cur:
        cur.execute("""SELECT r.id,r.doctor_id,d.full_name,r.rating,r.comment,r.created_at,r.user_id,
                              u.first_name,u.last_name,u.username
                       FROM reviews r JOIN users u ON u.id=r.user_id LEFT JOIN doctors d ON d.id=r.doctor_id
                       WHERE r.clinic_id=%s ORDER BY r.created_at DESC LIMIT %s""", (clinic_id, limit))
        rows = cur.fetchall()
    out = []
    for rid, did, dname, rating, comment, created, uid, first, last, username in rows:
        author = (first + (" " + last[:1] + "." if last else "")) if first else "Пайдаланушы"
        out.append({"id": rid, "doctor_id": did, "doctor": dname, "rating": rating, "comment": comment,
                    "created_at": created.isoformat(), "author": author, "mine": uid == user_id})
    return out
