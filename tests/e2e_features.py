"""Optional browser check of the Practice 9 features (needs: pip install playwright, Chrome, server on 127.0.0.1:8000).
Creates a temporary account; remove it afterwards (username starts with 'tester')."""
import json, os, secrets, sys
from playwright.sync_api import sync_playwright
B='http://127.0.0.1:8000'; out=os.environ.get('E2E_OUT','/tmp/e2e_shots'); os.makedirs(out,exist_ok=True); log=[]
errors=[]
def ok(name,cond,info=''):
    log.append((name,bool(cond),info)); print(('PASS' if cond else 'FAIL'),name,info)
u='tester'+secrets.token_hex(3); pw=secrets.token_urlsafe(12)
with sync_playwright() as p:
    br=p.chromium.launch(executable_path='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')
    ctx=br.new_context(viewport={'width':1280,'height':800},locale='kk-KZ',accept_downloads=True); pg=ctx.new_page()
    pg.on('pageerror',lambda e:errors.append(str(e)))
    def shot(n): pg.wait_for_timeout(500); pg.screenshot(path=f'{out}/{n}.png')
    pg.goto(B+'/register.html'); pg.fill('#first-name','Тест'); pg.fill('#last-name','Пайдаланушы'); pg.fill('#username',u); pg.fill('#password',pw); pg.fill('#confirm',pw); pg.click('button[type=submit]'); pg.wait_for_url('**/index.html'); pg.wait_for_selector('#coverage .stat')
    # --- feature 3: recent searches
    pg.select_option('#hero-search select[name=city]','Алматы')
    pg.fill('#hero-search input[name=q]','Консультация'); pg.press('#hero-search input[name=q]','Enter'); pg.wait_for_url('**/results.html*'); pg.wait_for_selector('.offer')
    pg.fill('#query','Приём'); pg.press('#query','Enter'); pg.wait_for_timeout(300)
    pg.goto(B+'/index.html'); pg.wait_for_selector('#coverage .stat')
    chips=pg.eval_on_selector_all('#recent .chip','e=>e.map(x=>x.textContent)')
    ok('recent: 2 searches stored, newest first',chips==['Приём','Консультация'],str(chips)); shot('01_home_recent')
    pg.click('#recent .chip >> nth=1'); pg.wait_for_url('**q=%D0%9A%D0%BE%D0%BD%D1%81*'); pg.wait_for_selector('.offer')
    ok('recent: chip opens results with query',pg.input_value('#query')=='Консультация')
    pg.click('#recent-clear'); ok('recent: clear works',pg.is_hidden('#recent-box'))
    # damaged storage must not crash
    pg.evaluate("localStorage.setItem('msp_recent','{bad json')"); pg.reload(); pg.wait_for_selector('.offer')
    ok('recent: damaged storage ignored',pg.is_hidden('#recent-box') and not errors,str(errors))
    pg.evaluate("localStorage.removeItem('msp_recent')")
    # --- feature 1: favourites
    pg.goto(B+'/results.html?q=Консультация&city=Алматы'); pg.wait_for_selector('.offer')
    cnt=pg.inner_text('#result-count'); shot('02_results_before_fav')
    pg.click('.fav >> nth=0'); pg.wait_for_selector('.toast:not([hidden])'); pg.click('.fav >> nth=1') if False else None
    shot('03_fav_toast')
    pg.wait_for_timeout(300); pg.click('.fav >> nth=1'); pg.wait_for_timeout(500)
    ok('fav: two buttons pressed',pg.eval_on_selector_all('.fav','e=>e.slice(0,2).map(x=>x.getAttribute("aria-pressed"))')==['true','true'])
    ok('fav: counter updated',pg.inner_text('#only-fav-label')=='Тек таңдаулылар (2)',pg.inner_text('#only-fav-label'))
    pg.reload(); pg.wait_for_selector('.offer')
    ok('fav: saved on server (survives reload)',pg.inner_text('#only-fav-label')=='Тек таңдаулылар (2)')
    pg.goto(B+'/results.html?fav=1'); pg.wait_for_selector('.offer')
    ok('fav: nav link opens favourites only',pg.inner_text('#result-count').startswith('2 '),pg.inner_text('#result-count')); shot('04_fav_only')
    # --- feature 2: CSV
    pg.goto(B+'/results.html?q=Консультация'); pg.wait_for_selector('.offer'); n_shown=int(pg.inner_text('#result-count').split()[0])
    with pg.expect_download() as d: pg.click('#export')
    path=f'{out}/export.csv'; d.value.save_as(path); raw=open(path,'rb').read(); txt=raw.decode('utf-8')
    lines=[l for l in txt.split('\r\n') if l]
    ok('csv: UTF-8 BOM',raw[:3]==b'\xef\xbb\xbf'); ok('csv: header + all rows',len(lines)==n_shown+1,f'{len(lines)-1} rows vs {n_shown} shown')
    ok('csv: filename',d.value.suggested_filename.startswith('medserviceprice_') and d.value.suggested_filename.endswith('.csv'),d.value.suggested_filename)
    shot('05_csv_toast'); open(out+'/csv_head.txt','w',encoding='utf-8').write('\n'.join(lines[:4]))
    inj=pg.evaluate("MSPFeatures.Csv.build([{service:'=1+1',clinic:'A\"B',city:'x',address:'',price:0,price_kind:'clarify',checked_at:'2026-12-03T10:00:00+00:00',source:'https://e.kz'}])")
    ok('csv: formula and quote escaped',"\"'=1+1\"" in inj and 'A""B' in inj)
    pg.fill('#query','zzzzzzz'); pg.wait_for_timeout(300); pg.click('#export'); pg.wait_for_selector('.toast.error'); ok('csv: empty result gives message',pg.inner_text('.toast').startswith('Жүктейтін нәтиже жоқ')); shot('06_csv_empty')
    # --- unfavourite & empty state
    pg.goto(B+'/results.html?fav=1'); pg.wait_for_selector('.offer')
    pg.click('.fav >> nth=0'); pg.wait_for_timeout(500); pg.click('.fav >> nth=0'); pg.wait_for_timeout(600)
    ok('fav: empty state text','Таңдаулылар тізімі бос' in pg.inner_text('#result-list'),pg.inner_text('#result-list')[:60]); shot('07_fav_empty')
    # --- regression: core scenario
    pg.goto(B+'/results.html'); pg.wait_for_selector('.offer')
    pg.fill('#query','Консультация'); pg.wait_for_timeout(400)
    href=pg.get_attribute('.offer a[href^="clinic.html"]','href'); pg.goto(B+'/'+href); pg.wait_for_selector('.service-line')
    ok('regression: search -> clinic page',pg.inner_text('#clinic-name')!='' )
    pg.goto(B+'/results.html'); pg.wait_for_selector('.offer'); pg.check('input[data-id] >> nth=0'); pg.check('input[data-id] >> nth=1'); pg.click('#compare-btn'); pg.wait_for_timeout(300)
    ok('regression: compare dialog',pg.is_visible('#compare-dialog'))
    ok('no JS errors on any page',not errors,str(errors))
    # unauthenticated API
    ctx2=br.new_context(); r=ctx2.request.get(B+'/api/favorites'); ok('api: anonymous -> 401',r.status==401,str(r.status))
    r=ctx2.request.get(B+'/js/features.js',max_redirects=0); ok('static: features.js protected',r.status in (302,303),str(r.status))
    br.close()
pass
print(sum(1 for l in log if l[1]),'/',len(log),'passed')
