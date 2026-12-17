"""Practice 10 system test (29 test cases, browser + raw HTTP).
Usage: python tests/e2e_system.py [label]
Needs: running server on 127.0.0.1:8000 with the PostgreSQL database, Google Chrome (CHROME_PATH), `pip install playwright`.
Creates temporary users named tester* (delete them afterwards); screenshots go to shots10_<label>/."""
import json, os, secrets, socket, sys, urllib.request, urllib.error
from playwright.sync_api import sync_playwright
label=sys.argv[1] if len(sys.argv)>1 else 'run'; out=f'shots10_{label}'; os.makedirs(out,exist_ok=True)
B='http://127.0.0.1:8000'; H,P='127.0.0.1',8000
R={}
def rec(tc,ok,info=''): R[tc]={'ok':bool(ok),'info':str(info)}; print(('PASS' if ok else 'FAIL'),tc,info)
def raw(b,t=5):
    s=socket.create_connection((H,P),timeout=t); s.sendall(b); buf=b''
    try:
        while True:
            c=s.recv(65536)
            if not c: break
            buf+=c
    except Exception: pass
    s.close(); return buf
def post(path,body,headers=None,cl=None):
    b=body if isinstance(body,bytes) else json.dumps(body).encode()
    h={'Content-Type':'application/json','Content-Length':str(len(b) if cl is None else cl),'Host':f'{H}:{P}'}; h.update(headers or {})
    return raw((f'POST {path} HTTP/1.1\r\n'+''.join(f'{k}: {v}\r\n' for k,v in h.items())+'Connection: close\r\n\r\n').encode()+b)
def code(b): return int(b.split(b' ',2)[1]) if b.startswith(b'HTTP') else 0
u='tester'+secrets.token_hex(3); pw='Pw-'+secrets.token_urlsafe(9); errs=[]
with sync_playwright() as p:
    br=p.chromium.launch(executable_path=os.environ.get('CHROME_PATH','/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'))
    ctx=br.new_context(viewport={'width':1280,'height':800},locale='kk-KZ',accept_downloads=True); pg=ctx.new_page()
    pg.on('pageerror',lambda e:errs.append(str(e)))
    csp=[]; pg.on('console',lambda m:csp.append(m.text) if 'Content Security Policy' in m.text else None)
    def shot(n,full=False): pg.wait_for_timeout(500); pg.screenshot(path=f'{out}/{n}.png',full_page=full)
    # ---- F1 registration
    pg.goto(B+'/register.html'); pg.fill('#first-name','Тест'); pg.fill('#last-name','Пайдаланушы'); pg.fill('#username',u); pg.fill('#password','short'); pg.fill('#confirm','other'); pg.click('button[type=submit]'); pg.wait_for_timeout(400)
    msgs=pg.eval_on_selector_all('.field-error','e=>e.map(x=>x.textContent)')
    rec('TC-02',len(msgs)>=1 and 'register' in pg.url and pg.input_value('#username')==u,str(msgs)); shot('TC-02_register_errors')
    pg.fill('#password',pw); pg.fill('#confirm',pw); pg.click('button[type=submit]'); pg.wait_for_url('**/index.html',timeout=8000); pg.wait_for_selector('#coverage .stat')
    rec('TC-01','Тіркелу сәтті' in (pg.inner_text('.toast') if pg.query_selector('.toast') else '') ,'home opened, toast='+(pg.inner_text('.toast') if pg.query_selector('.toast') else 'none')); shot('TC-01_after_register')
    import random,string
    bnd=''.join(random.choices(string.ascii_lowercase,k=3))
    ok1=code(post('/api/register',{'username':bnd,'password':'12345678','first_name':'A','last_name':'B'}))
    ok2=code(post('/api/register',{'username':'ab','password':'12345678','first_name':'A','last_name':'B'}))
    ok3=code(post('/api/register',{'username':'abcd','password':'1234567','first_name':'A','last_name':'B'}))
    rec('TC-03',(ok1,ok2,ok3)==(201,400,400),f'3/8 chars->{ok1}, 2 chars->{ok2}, 7 chars->{ok3}')
    nul=code(post('/api/register',{'username':'x\u0000yz','password':'LongPass123','first_name':'A','last_name':'B'}))
    ph=code(post('/api/register',{'username':u+'ph','password':pw,'first_name':'A','last_name':'B','phone':'-------'}))
    rec('TC-04',nul==400 and ph==400,f'NUL in username->{nul or "no response"}, phone "-------"->{ph}')
    # ---- F2 login/logout
    pg.click('#logout'); pg.wait_for_url('**/login.html')
    pg.fill('#username',u); pg.fill('#password','wrong-password'); pg.click('button[type=submit]'); pg.wait_for_timeout(600)
    err=pg.inner_text('.field-error') if pg.query_selector('.field-error') else ''
    rec('TC-06','қате' in err and pg.input_value('#username')==u,err); shot('TC-06_login_error')
    pg.fill('#username',''); pg.fill('#password',''); pg.click('button[type=submit]'); pg.wait_for_timeout(300)
    rec('TC-07',pg.eval_on_selector_all('.field-error','e=>e.length')==2,str(pg.eval_on_selector_all('.field-error','e=>e.map(x=>x.textContent)')))
    pg.fill('#username',u); pg.fill('#password',pw); pg.press('#password','Enter'); pg.wait_for_url('**/index.html'); rec('TC-05',True,'Enter submits, home opened')
    pg.click('#logout'); pg.wait_for_url('**/login.html'); pg.go_back(); pg.wait_for_timeout(600); rec('TC-09','login.html' in pg.url,pg.url)
    r=urllib.request.build_opener(urllib.request.HTTPRedirectHandler()).open(B+'/results.html'); rec('TC-10',r.geturl().endswith('/login.html'),r.geturl())
    pg2=ctx.new_page(); pg2.goto('http://localhost:8000/login.html'); pg2.fill('#username',u); pg2.fill('#password',pw); pg2.press('#password','Enter'); pg2.wait_for_timeout(1500)
    rec('TC-08','index.html' in pg2.url,'url='+pg2.url+' msg='+(pg2.inner_text('#form-error') if pg2.query_selector('#form-error') else '')); pg2.screenshot(path=f'{out}/TC-08_localhost_login.png'); pg2.close()
    pg.goto(B+'/login.html'); pg.fill('#username',u); pg.fill('#password',pw); pg.press('#password','Enter'); pg.wait_for_url('**/index.html'); pg.wait_for_selector('#coverage .stat')
    # ---- F3 search/filter/sort/pagination
    pg.evaluate("localStorage.clear()")
    pg.goto(B+'/results.html?q=Консультация&city=Алматы'); pg.wait_for_selector('.offer')
    cnt=pg.inner_text('#result-count'); first=pg.inner_text('.offer-side strong')
    rec('TC-11',cnt.startswith('5 ') and first.replace('\xa0',' ').startswith('15'),f'{cnt}; first={first}'); shot('TC-11_search')
    pg.fill('#query','zzzzzzzz'); pg.wait_for_timeout(300)
    rec('TC-12','Нәтиже табылмады' in pg.inner_text('#result-list') and pg.inner_text('#result-count').startswith('0'),pg.inner_text('#result-count')); shot('TC-12_empty')
    pg.goto(B+'/results.html'); pg.wait_for_selector('.offer')
    res=[]
    pg.fill('#min-price','20000'); pg.fill('#max-price','100'); pg.wait_for_timeout(300); res.append(('min>max msg',bool(pg.inner_text('#price-error'))))
    pg.fill('#min-price','5000'); pg.fill('#max-price','5000'); pg.wait_for_timeout(300); n_eq=pg.inner_text('#result-count'); allp=pg.evaluate("[...document.querySelectorAll('.offer-side strong')].map(e=>e.textContent.replace(/\\D/g,''))"); res.append(('min=max only 5000',all(x=='5000' for x in allp) and not pg.inner_text('#price-error')))
    pg.fill('#min-price','99999999999999999999'); pg.fill('#max-price',''); pg.wait_for_timeout(300); res.append(('huge min -> 0',pg.inner_text('#result-count').startswith('0')))
    pg.fill('#min-price',''); pg.fill('#max-price','')
    rec('TC-13',all(x[1] for x in res),str(res)); 
    pg.fill('#min-price','20000'); pg.fill('#max-price','100'); pg.wait_for_timeout(300); shot('TC-13_price_error'); pg.fill('#min-price',''); pg.fill('#max-price','')
    def nums(): return [int(s) for s in pg.evaluate("[...document.querySelectorAll('.offer-side strong')].map(e=>e.textContent.replace(/\\D/g,''))") if s]
    a=nums(); pg.select_option('#sort','desc'); pg.wait_for_timeout(300); d=nums(); pg.select_option('#sort','name'); pg.wait_for_timeout(300); pg.select_option('#sort','asc')
    rec('TC-14',a==sorted(a) and d==sorted(d,reverse=True),f'asc {a[:3]}, desc {d[:3]}')
    pg.goto(B+'/results.html?q=Консультация&city=Алматы'); pg.wait_for_selector('.offer'); vis=pg.is_visible('#more'); txt=pg.inner_text('#more'); shot('TC-15_pagination_few',full=False)
    pg.goto(B+'/results.html'); pg.wait_for_selector('.offer'); n=int(pg.inner_text('#result-count').split()[0]); cl=0
    while pg.is_visible('#more') and cl<100: pg.click('#more'); cl+=1
    rec('TC-15',(not vis) and pg.eval_on_selector_all('.offer','e=>e.length')==n and cl==-(-n//20)-1,f'few results: button visible={vis} text="{txt}"; {n} items loaded in {cl} clicks')
    # ---- F4 compare
    pg.goto(B+'/results.html?q=Консультация'); pg.wait_for_selector('.offer'); boxes=pg.query_selector_all('input[data-id]')
    for bx in boxes[:3]: bx.check()
    boxes[3].click(force=True); pg.wait_for_timeout(300)
    blocked=(not boxes[3].is_checked()) and pg.inner_text('#compare-count').startswith('3') and 'үш' in pg.inner_text('.toast')
    pg.click('#compare-btn'); pg.wait_for_timeout(300); shot('TC-16_compare'); rec('TC-16',blocked and pg.eval_on_selector_all('.comparison > div','e=>e.length')==3,'3 cards in dialog, 4th blocked with toast'); pg.click('#close-dialog')
    # ---- F5 clinic
    pg.goto(B+'/results.html?q=Консультация&city=Алматы'); pg.wait_for_selector('.offer'); href=pg.get_attribute('.offer a[href^="clinic.html"]','href'); pg.goto(B+'/'+href); pg.wait_for_selector('.service-line')
    rec('TC-17',pg.inner_text('#clinic-name')=='Клиника доктора Епифанова' and '+7' in pg.inner_text('#clinic-phone'),pg.inner_text('#clinic-name')); shot('TC-17_clinic')
    pg.goto(B+'/clinic.html?id=nope'); pg.wait_for_selector('.empty'); rec('TC-18','Клиника табылмады' in pg.inner_text('.empty'),'message shown')
    # ---- F6 favourites
    pg.goto(B+'/results.html?q=Консультация&city=Алматы'); pg.wait_for_selector('.offer'); pg.click('.fav >> nth=0'); pg.wait_for_timeout(600); pg.reload(); pg.wait_for_selector('.offer')
    rec('TC-19',pg.get_attribute('.fav >> nth=0','aria-pressed')=='true' and pg.inner_text('#only-fav-label')=='Тек таңдаулылар (1)','survives reload'); shot('TC-19_favourite')
    pg.click('.fav >> nth=0'); pg.wait_for_timeout(500)
    ck=ctx.cookies(); cookie='; '.join(f"{c['name']}={c['value']}" for c in ck)
    def api(path,body,cookie=cookie):
        r=post(path,body,{'Cookie':cookie} if cookie else None); return code(r)
    st=(api('/api/favorites/add',{'offer_id':'1'}),api('/api/favorites/add',{'offer_id':True}),api('/api/favorites/add',{'offer_id':10**9}),api('/api/favorites/add',{'offer_id':1},''))
    rec('TC-20',st==(400,400,404,401),f'"1"->{st[0]}, true->{st[1]}, unknown->{st[2]}, anonymous->{st[3]}')
    # ---- F7 CSV
    pg.goto(B+'/results.html?q=Консультация'); pg.wait_for_selector('.offer'); n=int(pg.inner_text('#result-count').split()[0])
    with pg.expect_download() as dl: pg.click('#export')
    dl.value.save_as(f'{out}/export.csv'); rawb=open(f'{out}/export.csv','rb').read(); lines=[l for l in rawb.decode('utf-8').split('\r\n') if l]
    rec('TC-22',rawb[:3]==b'\xef\xbb\xbf' and len(lines)==n+1,f'{len(lines)-1} rows / {n} shown')
    pg.fill('#query','zzzzzzz'); pg.wait_for_timeout(300); pg.click('#export'); pg.wait_for_selector('.toast.error'); rec('TC-23','Жүктейтін нәтиже жоқ' in pg.inner_text('.toast'),pg.inner_text('.toast')); shot('TC-23_csv_empty')
    # ---- F8 recent
    pg.goto(B+'/results.html'); pg.wait_for_selector('.offer'); pg.evaluate("localStorage.removeItem('msp_recent')")
    for q in ('аа1','бб2','вв3','гг4','дд5','ее6','аа1'):
        pg.fill('#query',q); pg.press('#query','Enter'); pg.wait_for_timeout(120)
    chips=pg.eval_on_selector_all('#recent .chip','e=>e.map(x=>x.textContent)'); rec('TC-24',chips==['аа1','ее6','дд5','гг4','вв3'],str(chips))
    pg.evaluate("localStorage.setItem('msp_recent','{bad')"); pg.reload(); pg.wait_for_selector('#result-count'); rec('TC-25',pg.is_hidden('#recent-box') and not errs,str(errs))
    pg.evaluate("localStorage.clear()")
    # ---- F10 security
    r=post('/api/login',{'username':'a','password':'b'},cl='abc'); rec('TC-28',code(r)==400,f'Content-Length: abc -> {code(r) or "no response (connection dropped)"}')
    hdr=raw(b'GET /login.html HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n').split(b'\r\n\r\n')[0].decode().lower()
    rec('TC-29','x-frame-options' in hdr and 'content-security-policy' in hdr,'X-Frame-Options:'+str('x-frame-options' in hdr)+' CSP:'+str('content-security-policy' in hdr))
    pg.goto(B+'/results.html?q=%3Cimg%20src%3Dx%20onerror%3Dalert(1)%3E'); pg.wait_for_selector('#result-count'); pg.press('#query','Enter'); pg.wait_for_timeout(300)
    rec('TC-30',pg.eval_on_selector_all('img[src="x"]','e=>e.length')==0 and not errs,'no injected element')
    # ---- F11 mobile
    pg.set_viewport_size({'width':390,'height':800}); bad=[]
    for path in ('/index.html','/results.html','/results.html?q=Консультация&city=Алматы','/clinic.html?id=epifanov-almaty'):
        pg.goto(B+path); pg.wait_for_timeout(900)
        if 'results' in path: pg.wait_for_selector('.offer')
        pg.wait_for_timeout(500); sw=pg.evaluate('document.documentElement.scrollWidth')
        wide=pg.evaluate("[...document.querySelectorAll('body *')].filter(e=>e.getBoundingClientRect().right>392&&e.getBoundingClientRect().width>0&&!e.closest('[hidden],dialog')).length")
        if sw>391 or wide: bad.append((path,sw,wide))
    pg.goto(B+'/results.html?q=Консультация&city=Алматы'); pg.wait_for_selector('.offer'); shot('TC-31_mobile')
    rec('TC-31',not bad,'overflow: '+str(bad) if bad else 'no horizontal scroll on 3 pages')
    rec('TC-32',not csp,'CSP violations: '+str(csp[:2]))
    br.close()
json.dump(R,open(f'suite10_{label}.json','w'),ensure_ascii=False,indent=1)
print(sum(v['ok'] for v in R.values()),'/',len(R),'passed')
