"""Platform operator tool for the B2B programme (there is no admin web page on purpose: it keeps the attack surface small).

  python scripts/partners.py list                          # new partner applications
  python scripts/partners.py create-clinic --key K --name N --city C --website URL [--address A --phone P]
  python scripts/partners.py approve ID --clinic-key K [--username U]   # make clinic a partner + create its account
  python scripts/partners.py reject ID
  python scripts/partners.py add-account --clinic-key K --username U    # another login for an existing partner clinic
Passwords are generated and printed once; the database stores only the hash.
"""
import argparse
import os
import secrets
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import validators as v
from db import connection
from server import password_hash


def make_account(cur, clinic_key, username):
    username = v.text(username, "Логин", 3, 80)
    cur.execute("SELECT id FROM clinics WHERE source_key=%s", (clinic_key,))
    row = cur.fetchone()
    if not row:
        raise SystemExit("Клиника табылмады: " + clinic_key)
    cur.execute("UPDATE clinics SET is_partner=true, partner_since=COALESCE(partner_since, now()) WHERE id=%s", (row[0],))
    password = secrets.token_urlsafe(12)
    cur.execute("INSERT INTO users(username,first_name,last_name,password_hash,role,clinic_id) VALUES (%s,'Клиника','Серіктес',%s,'partner',%s)",
                (username, password_hash(password), row[0]))
    print(f"Серіктес аккаунты жасалды.\n  логин:    {username}\n  құпиясөз: {password}\n(құпиясөз қайта көрсетілмейді; кіру: /login.html, кабинет: /cabinet.html)")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    c = sub.add_parser("create-clinic")
    for f in ("key", "name", "city", "website"): c.add_argument("--" + f, required=True)
    for f in ("address", "phone"): c.add_argument("--" + f, default="")
    a = sub.add_parser("approve"); a.add_argument("id", type=int); a.add_argument("--clinic-key", required=True); a.add_argument("--username")
    r = sub.add_parser("reject"); r.add_argument("id", type=int)
    n = sub.add_parser("add-account"); n.add_argument("--clinic-key", required=True); n.add_argument("--username", required=True)
    args = p.parse_args()
    db = connection()
    with db, db.cursor() as cur:
        if args.cmd == "list":
            cur.execute("SELECT id,status,created_at,clinic_name,city,contact_name,phone,email,message FROM partner_applications ORDER BY id")
            rows = cur.fetchall()
            for r_ in rows:
                print(f"#{r_[0]} [{r_[1]}] {r_[2]:%d.%m.%Y %H:%M}  {r_[3]} ({r_[4]}) · {r_[5]} · {r_[6]} · {r_[7]}" + (f"\n     {r_[8]}" if r_[8] else ""))
            print(f"барлығы: {len(rows)}")
        elif args.cmd == "create-clinic":
            if not args.website.startswith("https://"):
                raise SystemExit("Сайт https:// деп басталуы керек")
            cur.execute("""INSERT INTO clinics(source_key,name,city,address,phone,website,metadata_source_url,metadata_note)
                           VALUES (%s,%s,%s,%s,%s,%s,%s,'Серіктес клиника: байланыс деректерін клиниканың өзі берген')""",
                        (args.key, args.name, args.city, args.address, args.phone, args.website, args.website))
            print("Клиника карточкасы жасалды:", args.key)
        elif args.cmd == "approve":
            cur.execute("SELECT status,contact_name FROM partner_applications WHERE id=%s FOR UPDATE", (args.id,))
            row = cur.fetchone()
            if not row or row[0] != "new":
                raise SystemExit("Жаңа өтінім табылмады")
            make_account(cur, args.clinic_key, args.username or "clinic_" + args.clinic_key.replace("-", "_")[:30])
            cur.execute("UPDATE partner_applications SET status='approved' WHERE id=%s", (args.id,))
        elif args.cmd == "reject":
            cur.execute("UPDATE partner_applications SET status='rejected' WHERE id=%s AND status='new'", (args.id,))
            print("Қабылданбады" if cur.rowcount else "Жаңа өтінім табылмады")
        elif args.cmd == "add-account":
            make_account(cur, args.clinic_key, args.username)


if __name__ == "__main__":
    main()
