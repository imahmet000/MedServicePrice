"""Import reviewed snapshots or refresh explicitly permitted sources."""
import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from psycopg2.extras import Json
from db import connection
from parsers.adapters import ADAPTERS
from parsers.access import Fetcher
from parsers.validation import validate_batch, timestamp, url, text

SOURCES = ROOT / 'parsers/sources.json'


def load_sources():
    sources = json.loads(SOURCES.read_text())
    if not isinstance(sources, list) or len({s['key'] for s in sources}) != len(sources):
        raise ValueError('Invalid or duplicate source configuration')
    for s in sources:
        text(s['key'], 'source key'); url(s['url'])
        c = s['clinic']
        for k in ('key', 'name', 'city'):
            text(c[k], k)
        url(c['website']); url(c['metadata_source_url']); timestamp(c['verified_at'])
        if s['mode'] not in ('manual', 'automatic', 'skipped'):
            raise ValueError('Invalid source mode')
    return sources


def register(db, source):
    c = source['clinic']
    with db, db.cursor() as cur:
        cur.execute('''INSERT INTO clinics(source_key,name,city,address,phone,website,verified_at,metadata_source_url,metadata_note)
          VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(source_key) DO UPDATE
          SET name=EXCLUDED.name,city=EXCLUDED.city,address=EXCLUDED.address,phone=EXCLUDED.phone,
          website=EXCLUDED.website,verified_at=EXCLUDED.verified_at,metadata_source_url=EXCLUDED.metadata_source_url,
          metadata_note=EXCLUDED.metadata_note WHERE clinics.verified_at <= EXCLUDED.verified_at RETURNING id''',
          (c['key'], c['name'], c['city'], c.get('address',''), c.get('phone',''), c['website'], c['verified_at'], c['metadata_source_url'], c.get('note','')))
        result = cur.fetchone()
        if result: clinic_id = result[0]
        else:
            cur.execute('SELECT id FROM clinics WHERE source_key=%s', (c['key'],)); clinic_id = cur.fetchone()[0]
        cur.execute('''INSERT INTO import_sources(key,clinic_id,url,adapter,mode,policy,scope)
          VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(key) DO UPDATE SET clinic_id=EXCLUDED.clinic_id,
          url=EXCLUDED.url,adapter=EXCLUDED.adapter,mode=EXCLUDED.mode,policy=EXCLUDED.policy,scope=EXCLUDED.scope''',
          (source['key'], clinic_id, source['url'], source['adapter'], source['mode'], Json(source['policy']), source['scope']))
    return clinic_id


def start_run(db, source):
    with db, db.cursor() as cur:
        cur.execute("INSERT INTO import_runs(source_key,status) VALUES (%s,'running') RETURNING id", (source['key'],))
        run = cur.fetchone()[0]
        cur.execute('UPDATE import_sources SET last_attempt_at=now() WHERE key=%s', (source['key'],))
    return run


def finish(db, run, status, message='', count=0, digest=None, observed=None):
    with db, db.cursor() as cur:
        cur.execute('UPDATE import_runs SET finished_at=now(),status=%s,message=%s,row_count=%s,content_hash=%s,observed_at=%s WHERE id=%s',
                    (status, message[:2000], count, digest, observed, run))


def import_batch(db, source, batch, clinic_id, run):
    validate_batch(batch, source)
    ADAPTERS[source['adapter']].review(batch)
    observed = timestamp(batch['observed_at'])
    digest = hashlib.sha256(json.dumps(batch, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    with db, db.cursor() as cur:
        cur.execute('SELECT pg_advisory_xact_lock(hashtext(%s))', (source['key'],))
        cur.execute('SELECT last_success_at FROM import_sources WHERE key=%s FOR UPDATE', (source['key'],))
        last = cur.fetchone()[0]
        if last and observed <= last:
            cur.execute("UPDATE import_runs SET status='unchanged',finished_at=now(),message=%s,content_hash=%s,observed_at=%s WHERE id=%s", ('Snapshot is not newer than last successful observation', digest, observed, run))
            return 0
        for r in batch['rows']:
            cur.execute('INSERT INTO services(name,category) VALUES (%s,%s) ON CONFLICT(name) DO UPDATE SET name=EXCLUDED.name RETURNING id', (r['name'], r['category']))
            service_id = cur.fetchone()[0]
            cur.execute('SELECT id, row_to_json(o) FROM offers o WHERE import_source_key=%s AND external_key=%s FOR UPDATE', (source['key'],r['key']))
            prior = cur.fetchone()
            if prior:
                cur.execute('INSERT INTO offer_history(offer_id,run_id,previous_value) VALUES (%s,%s,%s)', (prior[0],run,Json(prior[1])))
                cur.execute('''UPDATE offers SET service_id=%s,price_kzt=%s,price_max_kzt=%s,price_kind=%s,category=%s,note=%s,evidence=%s,source_checked_at=%s,available=true,stale_reason='' WHERE id=%s''',
                            (service_id,r['price'],r.get('max_price'),r['kind'],r['category'],r.get('note',''),r['evidence'],observed,prior[0]))
            else:
                cur.execute('''INSERT INTO offers(clinic_id,service_id,price_kzt,source_url,source_checked_at,import_source_key,external_key,category,price_kind,price_max_kzt,note,evidence)
                  VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)''',
                  (clinic_id,service_id,r['price'],source['url'],observed,source['key'],r['key'],r['category'],r['kind'],r.get('max_price'),r.get('note',''),r['evidence']))
        keys = [r['key'] for r in batch['rows']]
        if batch['complete']:
            cur.execute('SELECT id,row_to_json(o) FROM offers o WHERE import_source_key=%s AND available AND NOT (external_key=ANY(%s)) FOR UPDATE', (source['key'],keys))
        else:
            cur.execute('SELECT id,row_to_json(o) FROM offers o WHERE import_source_key=%s AND available AND external_key=ANY(%s) FOR UPDATE', (source['key'],batch.get('withdrawn',[])))
        for offer_id, previous in cur.fetchall():
            cur.execute('INSERT INTO offer_history(offer_id,run_id,previous_value) VALUES (%s,%s,%s)', (offer_id,run,Json(previous)))
            cur.execute("UPDATE offers SET available=false,stale_reason='Больше не подтверждается источником' WHERE id=%s", (offer_id,))
        cur.execute('UPDATE import_sources SET last_success_at=%s WHERE key=%s', (observed,source['key']))
        cur.execute("UPDATE import_runs SET status='success',finished_at=now(),row_count=%s,content_hash=%s,observed_at=%s WHERE id=%s", (len(keys),digest,observed,run))
    return len(keys)


def main():
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--register', action='store_true', help='register reviewed clinic/source metadata')
    group.add_argument('--manual', type=Path, help='import a freshly reviewed JSON snapshot')
    group.add_argument('--automatic', action='store_true', help='refresh only explicitly allowed sources')
    args = parser.parse_args()
    sources = load_sources()
    db = connection()
    errors = 0
    try:
        if args.register:
            for source in sources: register(db, source)
            print('Registered clinic sources:', len(sources))
        elif args.manual:
            batch = json.loads(args.manual.read_text())
            matches = [s for s in sources if s['key'] == batch.get('source_key')]
            if len(matches) != 1 or matches[0]['mode'] != 'manual': raise ValueError('Unknown or non-manual source')
            s = matches[0]; clinic = register(db,s); run = start_run(db,s)
            try:
                count = import_batch(db,s,batch,clinic,run)
                print(s['key'], 'imported:', count)
            except Exception as e:
                db.rollback(); finish(db,run,'failed',str(e)); raise
        else:
            fetcher = Fetcher()
            for s in sources:
                clinic = register(db,s); run = start_run(db,s)
                if s['mode'] != 'automatic':
                    finish(db,run,'skipped',s['policy'].get('reason','Not approved for automatic access'))
                    continue
                try:
                    adapter = ADAPTERS[s['adapter']]
                    if not hasattr(adapter,'parse_html'): raise ValueError('No automatic parser for source')
                    html = fetcher.price_page(s)
                    batch = {'source_key':s['key'],'source_url':s['url'],'currency':'KZT','observed_at':datetime.now(timezone.utc).isoformat(),'scope':s['scope'],'complete':True,'rows':adapter.parse_html(html)}
                    import_batch(db,s,batch,clinic,run)
                except Exception as e:
                    db.rollback(); finish(db,run,'failed',str(e)); print(s['key'],str(e),file=sys.stderr); errors += 1
    finally:
        db.close()
    if errors: sys.exit(1)

if __name__ == '__main__': main()
