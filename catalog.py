"""Catalog read layer: the single place that turns stored offers into API objects.

Interface (all dates ISO-8601 with time zone, all prices integer KZT or None):
    fetch_catalog(db)          -> {"services": [...], "offers": [...], "clinics": [...], "sources": [...]}
    fetch_clinic(db, key, user_id=None) -> {"clinic": {...}, "offers": [...], "doctors": [...], "reviews": [...]}  or None
Practice 11: clinics carry rating, review count, partner/demo flags; the clinic page adds doctors and reviews.
Errors: psycopg2.Error propagates; the HTTP layer converts it to 503.
"""

OFFER_FLAGS = """o.source_checked_at < now()-interval '30 days',
    EXISTS (SELECT 1 FROM import_runs r WHERE r.source_key=o.import_source_key
            AND r.status='failed' AND r.finished_at > o.source_checked_at)"""


def fetch_catalog(db):
    with db, db.cursor() as cur:
        cur.execute("SELECT DISTINCT s.id,s.name,o.category FROM services s JOIN offers o ON o.service_id=s.id "
                    "WHERE o.import_source_key IS NOT NULL ORDER BY o.category,s.name")
        services = [{"id": r[0], "name": r[1], "category": r[2]} for r in cur.fetchall()]
        cur.execute(f"""SELECT o.id,c.source_key,c.name,c.city,c.address,c.phone,c.website,s.name,o.price_kzt,
                       o.source_url,o.source_checked_at,o.category,o.price_kind,o.price_max_kzt,o.note,o.available,o.stale_reason,
                       {OFFER_FLAGS},c.metadata_note,c.is_partner,c.is_demo
                       FROM offers o JOIN clinics c ON c.id=o.clinic_id
                       JOIN services s ON s.id=o.service_id
                       WHERE o.import_source_key IS NOT NULL ORDER BY s.name,c.city,c.name""")
        offers = [{"id": r[0], "clinic_key": r[1], "clinic": r[2], "city": r[3], "address": r[4], "phone": r[5],
                   "website": r[6], "service": r[7], "price": r[8], "source": r[9],
                   "checked_at": r[10].isoformat(), "category": r[11], "price_kind": r[12], "price_max": r[13],
                   "note": r[14], "available": r[15], "stale_reason": r[16], "old": r[17],
                   "refresh_failed": r[18], "clinic_note": r[19], "partner": r[20], "demo": r[21]} for r in cur.fetchall()]
        cur.execute("""SELECT c.source_key,c.name,c.city,c.address,c.phone,c.website,c.verified_at,c.metadata_source_url,
                       c.metadata_note,c.is_partner,c.is_demo,rv.avg,COALESCE(rv.n,0),
                       (SELECT count(*) FROM doctors d WHERE d.clinic_id=c.id AND d.active)
                       FROM clinics c LEFT JOIN (SELECT clinic_id,round(avg(rating)::numeric,1) AS avg,count(*) AS n
                                                 FROM reviews WHERE doctor_id IS NULL GROUP BY clinic_id) rv ON rv.clinic_id=c.id
                       WHERE c.metadata_source_url IS NOT NULL ORDER BY c.city,c.name""")
        clinics = [{"key": r[0], "name": r[1], "city": r[2], "address": r[3], "phone": r[4], "website": r[5],
                    "verified_at": r[6].isoformat(), "metadata_source": r[7], "note": r[8], "partner": r[9], "demo": r[10],
                    "rating": float(r[11]) if r[11] is not None else None, "reviews": r[12], "doctors": r[13]}
                   for r in cur.fetchall()]
        cur.execute("SELECT key,mode,policy->>'reason' FROM import_sources ORDER BY key")
        sources = [{"key": r[0], "mode": r[1], "reason": r[2]} for r in cur.fetchall()]
    return {"services": services, "offers": offers, "clinics": clinics, "sources": sources}


def fetch_clinic(db, source_key, user_id=None):
    with db, db.cursor() as cur:
        cur.execute("SELECT id,source_key,name,city,address,phone,website,verified_at,metadata_source_url,metadata_note,"
                    "is_partner,is_demo,description,working_hours "
                    "FROM clinics WHERE source_key=%s AND metadata_source_url IS NOT NULL", (source_key,))
        c = cur.fetchone()
        if not c:
            return None
        cur.execute(f"""SELECT s.name,o.price_kzt,o.source_url,o.source_checked_at,o.category,o.price_kind,o.price_max_kzt,
                       o.note,o.available,o.stale_reason,{OFFER_FLAGS}
                       FROM offers o JOIN services s ON s.id=o.service_id
                       WHERE o.clinic_id=%s AND o.import_source_key IS NOT NULL ORDER BY s.name""", (c[0],))
        offers = [{"service": r[0], "price": r[1], "source": r[2], "checked_at": r[3].isoformat(), "category": r[4],
                   "price_kind": r[5], "price_max": r[6], "note": r[7], "available": r[8], "stale_reason": r[9],
                   "old": r[10], "refresh_failed": r[11]} for r in cur.fetchall()]
        cur.execute("SELECT round(avg(rating)::numeric,1),count(*) FROM reviews WHERE clinic_id=%s AND doctor_id IS NULL", (c[0],))
        avg, n = cur.fetchone()
    import booking, reviews  # local import: these modules are optional for the price-only tools
    return {"clinic": {"id": c[0], "source_key": c[1], "name": c[2], "city": c[3], "address": c[4], "phone": c[5],
                       "website": c[6], "verified_at": c[7].isoformat(), "metadata_source": c[8], "note": c[9],
                       "partner": c[10], "demo": c[11], "description": c[12], "working_hours": c[13],
                       "rating": float(avg) if avg is not None else None, "reviews": n},
            "offers": offers, "doctors": booking.doctors_of(db, c[0]), "reviews": reviews.for_clinic(db, c[0], user_id)}
