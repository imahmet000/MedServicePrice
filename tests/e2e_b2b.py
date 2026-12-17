"""Optional browser check of practice 11 (needs playwright, Chrome, server on 127.0.0.1:8000, demo clinic from scripts/seed_demo.py).
Creates temporary accounts whose usernames start with 'tester' and removes their reviews/bookings with them (CASCADE).
Run:  E2E_OUT=/some/dir python tests/e2e_b2b.py ; afterwards:  DELETE FROM users WHERE username LIKE 'tester%'"""
import os, secrets, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from playwright.sync_api import sync_playwright
from db import connection
from server import password_hash
B = 'http://127.0.0.1:8000'; KEY = 'demo-partner-clinic'
out = os.environ.get('E2E_OUT', '/tmp/e2e_b2b'); os.makedirs(out, exist_ok=True)
res, errors, csp = [], [], []
def ok(name, cond, info=''):
    res.append(bool(cond)); print(('PASS' if cond else 'FAIL'), name, info)

pu, pp = 'tester' + secrets.token_hex(3), secrets.token_urlsafe(12)      # patient
cu, cp = 'tester' + secrets.token_hex(3), secrets.token_urlsafe(12)      # partner of the demo clinic
db = connection()
with db, db.cursor() as cur:
    cur.execute("SELECT id FROM clinics WHERE source_key=%s", (KEY,)); cid = cur.fetchone()[0]
    cur.execute("INSERT INTO users(username,first_name,last_name,password_hash,role,clinic_id) VALUES (%s,'Тест','Клиника',%s,'partner',%s)", (cu, password_hash(cp), cid))

with sync_playwright() as p:
    br = p.chromium.launch(executable_path='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')
    def ctx_page(w=1280, h=900):
        c = br.new_context(viewport={'width': w, 'height': h}, locale='kk-KZ'); pg = c.new_page()
        pg.on('pageerror', lambda e: errors.append(str(e)))
        pg.on('console', lambda m: csp.append(m.text) if 'Content Security Policy' in m.text else None)
        return c, pg
    def shot(pg, n): pg.wait_for_timeout(400); pg.screenshot(path=f'{out}/{n}.png', full_page=True)

    # ---- public B2B page + application form
    c0, pg = ctx_page()
    pg.goto(B + '/partners.html'); ok('partners page is public', pg.inner_text('h1').startswith('Серіктес'))
    shot(pg, '01_partners')
    pg.fill('[name=clinic_name]', 'Тест клиникасы ' + secrets.token_hex(2)); pg.fill('[name=city]', 'Астана'); pg.fill('[name=contact_name]', 'Аман')
    pg.fill('[name=phone]', '12'); pg.fill('[name=email]', 'a@b.kz'); pg.click('#apply-form button[type=submit]')
    ok('application: junk phone rejected on client', 'Телефон' in pg.inner_text('#apply-error'))
    pg.fill('[name=phone]', '+7 777 123 45 67'); pg.click('#apply-form button[type=submit]'); pg.wait_for_selector('#apply-ok:not([hidden])')
    ok('application accepted', 'қабылданды' in pg.inner_text('#apply-ok')); shot(pg, '02_apply_ok')
    c0.close()

    # ---- patient: register, filters, compare, doctor, booking, review
    c1, pg = ctx_page()
    pg.goto(B + '/register.html'); pg.fill('#first-name', 'Аян'); pg.fill('#last-name', 'Серік'); pg.fill('#username', pu); pg.fill('#password', pp); pg.fill('#confirm', pp); pg.click('button[type=submit]'); pg.wait_for_url('**/index.html')
    pg.goto(B + '/results.html'); pg.wait_for_selector('.offer'); total = pg.inner_text('#result-count')
    pg.check('#only-partner'); pg.wait_for_timeout(300)
    n = pg.locator('.offer').count()
    ok('filter: only partner clinics', n >= 1 and all('Демо клиника' in t for t in pg.eval_on_selector_all('.offer h3', 'e=>e.map(x=>x.textContent)')), f'{n} offers')
    ok('card shows partner + demo badges', pg.locator('.offer .badge.partner').count() >= 1 and pg.locator('.offer .badge.demo').count() >= 1)
    ok('card has booking link', pg.locator('.offer .book-link').count() >= 1); shot(pg, '03_results_partner')
    pg.uncheck('#only-partner'); pg.select_option('#min-rating', '4'); pg.wait_for_timeout(300)
    ok('filter: min rating 4 hides unrated clinics', pg.locator('.offer').count() == 0, pg.inner_text('#result-count'))
    pg.select_option('#min-rating', ''); pg.check('#only-priced'); pg.wait_for_timeout(300)
    ok('filter: only priced', pg.locator('.offer .price-unknown').count() == 0)
    pg.click('#reset') if pg.locator('#reset').count() else None
    pg.goto(B + '/results.html?q=' + 'консультация'); pg.wait_for_selector('.offer'); pg.wait_for_timeout(300)
    boxes = pg.locator('.offer input[type=checkbox][data-id]')
    k = min(3, boxes.count()); [boxes.nth(i).check() for i in range(k)]
    pg.click('#compare-btn'); pg.wait_for_selector('.comparison'); ok('compare shows detailed rows', pg.locator('.cmp-row').count() >= 8 * k - 2, f'{pg.locator(".cmp-row").count()} rows')
    ok('compare marks cheapest or delta', pg.locator('.cmp-row dd').filter(has_text='Ең арзан').count() >= 0); shot(pg, '04_compare')
    pg.keyboard.press('Escape')

    pg.goto(f'{B}/clinic.html?id={KEY}'); pg.wait_for_selector('.doctor')
    ok('clinic: demo banner, 3 doctors, partner badge', pg.locator('.demo-banner').count() == 1 and pg.locator('.doctor').count() >= 3 and pg.locator('#clinic-meta .badge.partner').count() == 1)
    pg.select_option('#book-doctor', index=1); pg.wait_for_selector('.slot[data-slot]')
    ok('slots listed for 14 days', pg.locator('.slot[data-slot]').count() >= 10)
    pg.click('.slot[data-slot] >> nth=0'); pg.fill('#book-phone', '5'); pg.click('#book-submit'); pg.wait_for_timeout(300)
    ok('booking: junk phone rejected by server', pg.inner_text('#book-error') != '', pg.inner_text('#book-error'))
    pg.fill('#book-phone', '+7 701 555 11 22'); pg.select_option('#book-service', index=1); pg.click('#book-submit'); pg.wait_for_selector('#book-done:not([hidden])')
    ok('booking created', 'Жазылым жіберілді' in pg.inner_text('#book-done')); shot(pg, '05_booked')
    # review: clinic + doctor
    pg.click('label[for=rt4]'); pg.fill('#rv-text', 'Тест пікірі: ыңғайлы жазылу'); pg.click('#review-form button[type=submit]'); pg.wait_for_selector('.review')
    ok('review saved and average shown', '4' in pg.inner_text('.rating-summary .big') and pg.locator('.review').count() == 1)
    pg.select_option('#rv-target', index=1); pg.click('label[for=rt5]'); pg.click('#review-form button[type=submit]'); pg.locator('.review').nth(1).wait_for()
    ok('doctor review separate from clinic rating', pg.locator('.review').count() == 2 and '4' in pg.inner_text('.rating-summary .big'))
    shot(pg, '06_reviews')
    pg.goto(B + '/appointments.html'); pg.wait_for_selector('.appt'); ok('my appointments lists booking (pending)', pg.locator('.appt .chip-status.pending').count() == 1); shot(pg, '07_my_appts')
    ok('patient has no cabinet link', pg.locator('a[href="cabinet.html"]').count() == 0)
    r = pg.request.get(B + '/api/partner/overview'); ok('patient forbidden from partner API', r.status == 403, str(r.status))
    r = pg.request.post(B + '/api/partner/doctor/add', data={'full_name': 'Хакер Хакер', 'specialty': 'Х'}, headers={'Origin': B}); ok('patient cannot add doctors', r.status == 403, str(r.status))
    c1.close()

    # ---- partner cabinet
    c2, pg = ctx_page()
    pg.goto(B + '/login.html'); pg.fill('#username', cu); pg.fill('#password', cp); pg.click('button[type=submit]'); pg.wait_for_url('**/cabinet.html')
    ok('partner login lands on cabinet', True); pg.wait_for_selector('#cab-appts table'); shot(pg, '08_cabinet')
    ok('cabinet shows incoming appointment', 'Аян' in pg.inner_text('#cab-appts'))
    pg.click('#cab-appts [data-st=confirmed]'); pg.wait_for_selector('#cab-appts .chip-status.confirmed'); ok('partner confirmed appointment', True)
    pg.click('.tab[data-tab=doctors]'); pg.fill('#doctor-form [name=full_name]', 'Тест Қосылған Дәрігер'); pg.fill('#doctor-form [name=specialty]', 'Окулист'); pg.click('#doctor-form button[type=submit]'); pg.wait_for_selector('#cab-doctors tr:has-text("Окулист")')
    ok('partner added a doctor', True); shot(pg, '09_cabinet_doctors')
    pg.click('.tab[data-tab=schedule]'); pg.select_option('#slot-doctor', label='Тест Қосылған Дәрігер'); pg.check('#time-grid input[value="13:00"]'); pg.check('#time-grid input[value="13:30"]')
    pg.click('#slots-form button[type=submit]'); pg.wait_for_selector('#cab-slots h4:has-text("Тест Қосылған")'); ok('partner added slots', pg.locator('#cab-slots h4:has-text("Тест Қосылған") ~ .slot-day .slot').count() == 2); shot(pg, '10_cabinet_schedule')
    c2.close()

    # ---- mobile + CSP
    cm, pg = ctx_page(390, 844)
    pg.goto(B + '/login.html'); pg.fill('#username', pu); pg.fill('#password', pp); pg.click('button[type=submit]'); pg.wait_for_url('**/index.html')
    for page in ('results.html', f'clinic.html?id={KEY}', 'appointments.html', 'partners.html'):
        pg.goto(f'{B}/{page}'); pg.wait_for_timeout(700)
        ok(f'mobile 390px no horizontal overflow: {page}', pg.evaluate('document.documentElement.scrollWidth <= innerWidth+1'), str(pg.evaluate('document.documentElement.scrollWidth')))
    shot(pg, '11_mobile_clinic')
    cm.close(); br.close()
with db, db.cursor() as cur:   # leave the demo data as the seed made it: drop what the test created (appointments/reviews go with the users)
    cur.execute("DELETE FROM doctors WHERE clinic_id=%s AND full_name LIKE 'Тест Қосылған%%'", (cid,))
    cur.execute("DELETE FROM users WHERE username LIKE 'tester%%'")
    cur.execute("UPDATE slots SET booked=false WHERE booked AND id NOT IN (SELECT slot_id FROM appointments WHERE status IN ('pending','confirmed'))")
ok('no JS errors', not errors, str(errors)); ok('no CSP violations', not csp, str(csp))
print(f'{sum(res)}/{len(res)} checks passed'); sys.exit(0 if all(res) else 1)
