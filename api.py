"""JSON endpoints added in practice 11. Each handler is  fn(db, user_id, body) -> (status, data)  or  data.

ROUTES maps a POST path to (handler, needs_login). server.py does the HTTP work (origin, size, JSON, 503);
this module only turns module calls into HTTP statuses:
    ValueError -> 400, LookupError -> 404, PermissionError -> 403, booking.Conflict -> 409.
"""
import booking
import partners
import reviews
import validators as v


def _clinic_key(body):
    return body.get("clinic_key")


def review_save(db, uid, body):
    result = reviews.save(db, uid, _clinic_key(body), body.get("doctor_id"), body.get("rating"), body.get("comment"))
    return 201 if result["created"] else 200, {"ok": True, **result}


def review_delete(db, uid, body):
    return 200, {"ok": True, "deleted": reviews.delete(db, uid, _clinic_key(body), body.get("doctor_id"))}


def appointment_book(db, uid, body):
    result = booking.book(db, uid, body.get("slot_id"), body.get("service"), body.get("comment"), body.get("phone"))
    return 201, {"ok": True, **result}


def appointment_cancel(db, uid, body):
    return 200, {"ok": booking.cancel(db, uid, body.get("id"))}


def partner_apply(db, uid, body):
    return 201, {"ok": True, "id": partners.apply(db, body)}


def doctor_add(db, uid, body):
    return 201, {"ok": True, "id": partners.add_doctor(db, partners.clinic_of(db, uid), body)}


def doctor_active(db, uid, body):
    return 200, {"ok": partners.set_doctor_active(db, partners.clinic_of(db, uid), body.get("id"), body.get("active"))}


def slots_add(db, uid, body):
    added = partners.add_slots(db, partners.clinic_of(db, uid), body.get("doctor_id"), body.get("date"), body.get("times"), body.get("duration", 30))
    return 200, {"ok": True, "added": added}


def slot_remove(db, uid, body):
    return 200, {"ok": partners.remove_slot(db, partners.clinic_of(db, uid), body.get("id"))}


def appointment_status(db, uid, body):
    return 200, {"ok": partners.set_status(db, partners.clinic_of(db, uid), body.get("id"), body.get("status"))}


ROUTES = {
    "/api/reviews/save": (review_save, True),
    "/api/reviews/delete": (review_delete, True),
    "/api/appointments/book": (appointment_book, True),
    "/api/appointments/cancel": (appointment_cancel, True),
    "/api/partner/apply": (partner_apply, False),
    "/api/partner/doctor/add": (doctor_add, True),
    "/api/partner/doctor/active": (doctor_active, True),
    "/api/partner/slots/add": (slots_add, True),
    "/api/partner/slots/remove": (slot_remove, True),
    "/api/partner/appointment/status": (appointment_status, True),
}


def run(handler, db, uid, body):
    """Call a route handler and map the domain errors to HTTP statuses."""
    try:
        out = handler(db, uid, body)
    except ValueError as e:
        return 400, {"error": str(e)}
    except LookupError as e:
        return 404, {"error": str(e)}
    except PermissionError as e:
        return 403, {"error": str(e)}
    except booking.Conflict as e:
        return 409, {"error": str(e)}
    return out if isinstance(out, tuple) else (200, out)


# ---- GET endpoints -------------------------------------------------------------------------------
def my_appointments(db, uid, query):
    return 200, {"appointments": booking.mine(db, uid)}


def slots(db, uid, query):
    try:
        doctor_id = int((query.get("doctor_id") or [""])[0])
    except ValueError:
        return 400, {"error": "Дәрігер нөмірі жарамсыз"}
    return run(lambda d, u, b: (200, {"slots": booking.free_slots(d, v.positive_int(doctor_id, "Дәрігер"))}), db, uid, {})


def partner_overview(db, uid, query):
    return run(lambda d, u, b: (200, partners.overview(d, partners.clinic_of(d, u))), db, uid, {})


def me_extra(cur, uid):
    """Role and clinic key of the signed-in user (for /api/me); takes an open cursor."""
    cur.execute("SELECT u.role,c.source_key FROM users u LEFT JOIN clinics c ON c.id=u.clinic_id WHERE u.id=%s", (uid,))
    row = cur.fetchone()
    return {"role": row[0], "clinic_key": row[1]} if row else {"role": "patient", "clinic_key": None}


GET_ROUTES = {"api/appointments": my_appointments, "api/slots": slots, "api/partner/overview": partner_overview}
