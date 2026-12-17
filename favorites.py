"""Feature 1: favourite offers (stored per user in PostgreSQL).

Interface (db is a psycopg2 connection; offer_id is a positive int):
    list_ids(db, user_id)        -> list[int]    newest first
    add(db, user_id, offer_id)   -> bool         True = added, False = was already there
    remove(db, user_id, offer_id)-> bool         True = removed, False = was not there
Errors: ValueError for a bad id or a full list (limit {LIMIT}); LookupError for an unknown offer;
psycopg2.Error propagates (the HTTP layer turns it into 503).
"""
LIMIT = 200


def _check(offer_id):
    # bool is a subclass of int: reject it explicitly (True would otherwise mean offer 1)
    if type(offer_id) is not int or offer_id <= 0:
        raise ValueError("Ұсыныс нөмірі жарамсыз")


def list_ids(db, user_id):
    with db, db.cursor() as cur:
        cur.execute("SELECT offer_id FROM favorites WHERE user_id=%s ORDER BY created_at DESC, offer_id", (user_id,))
        return [r[0] for r in cur.fetchall()]


def add(db, user_id, offer_id):
    _check(offer_id)
    with db, db.cursor() as cur:
        cur.execute("SELECT 1 FROM offers WHERE id=%s AND import_source_key IS NOT NULL", (offer_id,))
        if not cur.fetchone():
            raise LookupError("Ұсыныс табылмады")
        cur.execute("SELECT count(*) FROM favorites WHERE user_id=%s", (user_id,))
        if cur.fetchone()[0] >= LIMIT:
            raise ValueError("Таңдаулылар тізімі толы (ең көбі %d)" % LIMIT)
        cur.execute("INSERT INTO favorites(user_id,offer_id) VALUES (%s,%s) ON CONFLICT DO NOTHING", (user_id, offer_id))
        return cur.rowcount == 1


def remove(db, user_id, offer_id):
    _check(offer_id)
    with db, db.cursor() as cur:
        cur.execute("DELETE FROM favorites WHERE user_id=%s AND offer_id=%s", (user_id, offer_id))
        return cur.rowcount == 1
