(function () {
  'use strict';
  const params = new URLSearchParams(location.search);
  const page = document.body.dataset.page;
  const fmt = n => new Intl.NumberFormat('kk-KZ').format(n) + ' ₸';
  const escape = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const when = v => { if(!v) return '—'; const d=new Date(v), p=n=>String(n).padStart(2,'0'); return `${p(d.getDate())}.${p(d.getMonth()+1)}.${d.getFullYear()}`; };
  const unknown = o => o.price == null || o.price === 0;
  const toast = (m,t) => window.MSP && window.MSP.toast(m,t);
  const F = window.MSPFeatures;
  function renderRecent(onPick) {
    const box=document.querySelector('#recent-box'), holder=document.querySelector('#recent'); if(!box||!F) return;
    const list=F.Recent.get(); box.hidden=!list.length;
    holder.innerHTML=list.map(q=>`<button type="button" class="chip" data-q="${escape(q)}">${escape(q)}</button>`).join('');
    holder.onclick=e=>{const b=e.target.closest('[data-q]'); if(b) onPick(b.dataset.q);};
    document.querySelector('#recent-clear').onclick=()=>{F.Recent.clear(); renderRecent(onPick); toast('Соңғы іздеулер тазартылды');};
  }
  const price = o => unknown(o) ? 'Бағасын нақтылаңыз' : (o.price_kind==='from'?'бастап ':o.price_kind==='promotion'?'Акция: ':'') + fmt(o.price) + (o.price_kind==='range'?' – '+fmt(o.price_max):'');
  // Practice 11: ratings, partner badge, clinic lookup shared by cards, filters and comparison
  let CLINICS = {};
  const stars = (r, n) => r == null ? '<span class="rating none">Пікір әзірге жоқ</span>' : `<span class="rating" title="${r} / 5"><span class="stars" aria-hidden="true">${'★'.repeat(Math.round(r))}${'☆'.repeat(5-Math.round(r))}</span> <b>${String(r).replace('.',',')}</b> <small>(${n} пікір)</small></span>`;
  const badges = c => c ? `${c.partner?'<span class="badge partner">Серіктес · онлайн жазылу</span>':''}${c.demo?'<span class="badge demo">ДЕМО</span>':''}` : '';
  const status = o => !o.available ? 'Ескірген: дереккөз енді растамайды' : o.refresh_failed ? 'Тексеру қатесі: бұрынғы баға' : o.old ? '30 күннен артық тексерілмеген' : '';
  async function load(path) {
    const r = await fetch(path, {headers:{'Accept':'application/json'}});
    if (r.status === 401) { location.assign('/login.html'); throw new Error('Кіру қажет'); }
    const d = await r.json(); if (!r.ok) throw new Error(d.error || 'Сервер қатесі'); return d;
  }
  function fillServices(services) {
    document.querySelectorAll('#service-options').forEach(dl => dl.innerHTML = services.map(s => `<option value="${escape(s.name)}">${escape(s.category)}</option>`).join(''));
  }
  const savedCity = () => localStorage.getItem('msp_city') || '';
  function fillCities(offers, preset) {
    const cities = [...new Set(offers.map(o=>o.city).filter(Boolean))].sort((a,b)=>a.localeCompare(b,'kk'));
    document.querySelectorAll('select[name="city"],#city').forEach(sel => {
      const keep = sel.value; sel.innerHTML='<option value="">Барлық қалалар</option>'+cities.map(c=>`<option value="${escape(c)}">${escape(c)}</option>`).join('');
      const want=keep||preset||''; if (cities.includes(want)) sel.value=want;
    });
  }
  function card(o, comparison=false, checked=false, fav=false) {
    const source = o.source ? `<a href="${escape(o.source)}" target="_blank" rel="noopener noreferrer">Баға көзі ↗</a>` : '<span class="muted">Дереккөз көрсетілмеген</span>';
    return `<article class="offer"><div class="offer-logo">✚</div><div class="offer-main"><span class="tag">${escape(o.service)}</span><h3>${escape(o.clinic)}</h3><p class="meta-row">${stars((CLINICS[o.clinic_key]||{}).rating,(CLINICS[o.clinic_key]||{}).reviews||0)} ${badges(CLINICS[o.clinic_key])}</p><p>⌖ ${escape(o.city)} · ${escape(o.address||'Мекенжай көрсетілмеген')}</p><p>${escape(o.clinic_note||'')}</p><p>☎ ${escape(o.phone||'Телефон көрсетілмеген')} · Тексерілді: ${when(o.checked_at)}</p><p>${escape(o.note||'')} ${status(o)?'<strong>'+escape(status(o))+'</strong>':''}</p><p>${source} · <a href="${escape(o.website)}" target="_blank" rel="noopener noreferrer">Ресми сайт ↗</a></p><a href="clinic.html?id=${encodeURIComponent(o.clinic_key)}">Клиника дерегін ашу ↗</a>${(CLINICS[o.clinic_key]||{}).partner?` · <a class="book-link" href="clinic.html?id=${encodeURIComponent(o.clinic_key)}#booking">Дәрігерге жазылу →</a>`:''}</div><div class="offer-side"><strong class="${unknown(o)?'price-unknown':''}">${escape(price(o))}</strong>${comparison?'':`<label class="check"><input type="checkbox" data-id="${o.id}"${checked?' checked':''}> Салыстыру</label><button type="button" class="fav" data-fav="${o.id}" aria-pressed="${fav}">${fav?'★ Таңдаулыда':'☆ Таңдаулыға'}</button>`}</div></article>`;
  }
  function renderError(container, err) { container.innerHTML=`<div class="empty"><strong>Деректерді жүктеу мүмкін болмады</strong><p>${escape(err.message)}. Бетті жаңартыңыз немесе кейінірек қайталаңыз. <a href="index.html">Басты бетке өту</a></p></div>`; }
  async function initHome() {
    const root=document.querySelector('#home-offers'), coverage=document.querySelector('#coverage'), clinicsBox=document.querySelector('#clinics');
    document.querySelector('#hero-search').addEventListener('submit',()=>{const c=document.querySelector('#hero-search select[name="city"]').value;localStorage.setItem('msp_city',c); if(F) F.Recent.add(document.querySelector('#hero-search input[name="q"]').value);});
    renderRecent(q=>location.assign('results.html?q='+encodeURIComponent(q)));
    try {
      const d=await load('/api/catalog'); CLINICS=Object.fromEntries(d.clinics.map(c=>[c.key,c])); fillServices(d.services); fillCities(d.clinics, savedCity());
      const count=k=>d.offers.filter(o=>o.clinic_key===k).length;
      const withPrices=d.clinics.filter(c=>count(c.key)>0), without=d.clinics.filter(c=>count(c.key)===0);
      const cities=new Set(withPrices.map(c=>c.city));
      coverage.innerHTML=`<div class="stats"><div class="stat"><strong>${withPrices.length}</strong><span>клиникада баға бар</span></div><div class="stat"><strong>${d.offers.length}</strong><span>баға жолы</span></div><div class="stat"><strong>${cities.size}</strong><span>қала</span></div></div><p class="note">Каталог толық емес: тек дереккөзі тексерілген бағалар көрсетіледі. Бағаны клиникадан нақтылаңыз.</p>`;
      clinicsBox.innerHTML=`<h2>Клиникалар</h2><ul class="clinic-list">${withPrices.map(c=>`<li><a href="clinic.html?id=${encodeURIComponent(c.key)}">${escape(c.name)}</a> ${badges(c)}<span>${escape(c.city)} · ${count(c.key)} баға${c.rating!=null?' · ★ '+String(c.rating).replace('.',','):''}</span></li>`).join('')}</ul>`+(without.length?`<details class="more-list"><summary>Бағасы әзірге қосылмаған клиникалар (${without.length})</summary><ul class="clinic-list">${without.map(c=>`<li><a href="clinic.html?id=${encodeURIComponent(c.key)}">${escape(c.name)}</a><span>${escape(c.city)}</span></li>`).join('')}</ul></details>`:'');
      const quick=document.querySelector('#popular-services');
      quick.innerHTML=d.services.filter(s=>s.name.length<=30).slice(0,6).map(s=>`<a href="results.html?q=${encodeURIComponent(s.name)}" title="${escape(s.name)}">${escape(s.name)}</a>`).join('')||'<span>Қызметтер әзірге қосылмаған</span>';
      root.innerHTML=d.offers.filter(o=>o.available&&!o.old&&!o.refresh_failed&&!unknown(o)).slice(0,3).map(o=>`<div class="preview-row"><span>${escape(o.service)} · ${escape(o.clinic)}</span><strong>${escape(price(o))}</strong></div>`).join('')||'<div class="empty">Жақында тексерілген баға әзірге жоқ</div>';
    } catch(e){renderError(root,e);coverage.innerHTML='';clinicsBox.innerHTML='';}
  }
  async function initResults() {
    const clinicSel=document.querySelector('#clinic-filter'), minRating=document.querySelector('#min-rating'), onlyPartner=document.querySelector('#only-partner'), onlyPriced=document.querySelector('#only-priced'), onlyFresh=document.querySelector('#only-fresh');
    const query=document.querySelector('#query'), city=document.querySelector('#city'), category=document.querySelector('#category'), min=document.querySelector('#min-price'), max=document.querySelector('#max-price'), sort=document.querySelector('#sort'), list=document.querySelector('#result-list'), more=document.querySelector('#more'), perr=document.querySelector('#price-error');
    const PAGE=20; let shown=PAGE; const favs=new Set(), onlyFav=document.querySelector('#only-fav'); const selected=new Set(); query.value=params.get('q')||'';
    const requestedCity=params.has('city')?params.get('city'):savedCity();
    if(window.innerWidth<=680) document.querySelector('#filters').open=false;
    try {
      const d=await load('/api/catalog'); CLINICS=Object.fromEntries(d.clinics.map(c=>[c.key,c])); fillServices(d.services); fillCities(d.clinics); city.value=requestedCity;
      clinicSel.innerHTML='<option value="">Барлық клиникалар</option>'+[...new Set(d.offers.map(o=>o.clinic_key))].map(k=>CLINICS[k]).filter(Boolean).sort((a,b)=>a.name.localeCompare(b.name,'kk')).map(c=>`<option value="${escape(c.key)}">${escape(c.name)}</option>`).join('');
      try { (await F.Fav.ids()).forEach(i=>favs.add(i)); } catch(e) { toast('Таңдаулылар жүктелмеді: '+e.message,'error'); }
      onlyFav.checked=params.get('fav')==='1';
      category.innerHTML='<option value="">Барлық санаттар</option>'+[...new Set(d.offers.map(o=>o.category).filter(Boolean))].sort().map(c=>`<option value="${escape(c)}">${escape(c)}</option>`).join('');
      let current=[];
      const render=()=>{
        const q=query.value.trim().toLocaleLowerCase('kk-KZ'), bad=min.value!==''&&max.value!==''&&Number(min.value)>Number(max.value);
        perr.textContent=bad?'Ең төмен баға ең жоғары бағадан үлкен болмауы керек':''; min.setAttribute('aria-invalid',bad);
        const low=min.value===''||bad?0:Number(min.value), high=max.value===''||bad?Infinity:Number(max.value), priced=!bad&&(min.value!==''||max.value!=='');
        current=d.offers.filter(o=>(!q||o.service.toLocaleLowerCase('kk-KZ').includes(q))&&(!city.value||o.city===city.value)&&(!category.value||o.category===category.value)&&(!priced||(!unknown(o)&&o.price>=low&&o.price<=high))&&(!onlyFav.checked||favs.has(o.id))&&(!clinicSel.value||o.clinic_key===clinicSel.value)&&(!onlyPartner.checked||(CLINICS[o.clinic_key]||{}).partner)&&(!onlyPriced.checked||!unknown(o))&&(!onlyFresh.checked||(!o.old&&!o.refresh_failed&&o.available))&&(!minRating.value||((CLINICS[o.clinic_key]||{}).rating||0)>=Number(minRating.value)));
        const dir=sort.value==='desc'?-1:1;
        current.sort((a,b)=>sort.value==='rating'?(((CLINICS[b.clinic_key]||{}).rating||0)-((CLINICS[a.clinic_key]||{}).rating||0))||(((CLINICS[b.clinic_key]||{}).reviews||0)-((CLINICS[a.clinic_key]||{}).reviews||0))||(unknown(a)-unknown(b))||(a.price-b.price):sort.value==='name'?a.clinic.localeCompare(b.clinic,'kk'):unknown(a)!==unknown(b)?(unknown(a)?1:-1):dir*(a.price-b.price));
        document.querySelector('#result-count').textContent=`${current.length} нәтиже табылды`;
        document.querySelector('#only-fav-label').textContent=`Тек таңдаулылар (${favs.size})`;
        list.innerHTML=current.length?current.slice(0,shown).map(o=>card(o,false,selected.has(o.id),favs.has(o.id))).join(''):(onlyFav.checked&&!favs.size?'<div class="empty"><strong>Таңдаулылар тізімі бос</strong><p>Карточкадағы «☆ Таңдаулыға» батырмасын басып, ұсынысты сақтаңыз.</p></div>':'<div class="empty"><strong>Нәтиже табылмады</strong><p>Атаудың бір бөлігін жазып көріңіз немесе «Барлығын тазалау» батырмасын басыңыз.</p></div>');
        more.hidden=current.length<=shown; more.textContent=`Тағы көрсету (${Math.max(0,Math.min(PAGE,current.length-shown))})`;
        updateBar();
      };
      const refresh=()=>{shown=PAGE;render();};
      const updateBar=()=>{const bar=document.querySelector('#compare-bar');bar.hidden=!selected.size;document.querySelector('#compare-count').textContent=`${selected.size} нұсқа таңдалды`;document.querySelector('#compare-btn').disabled=selected.size<2;};
      [query,city,category,min,max,sort,onlyFav,clinicSel,minRating,onlyPartner,onlyPriced,onlyFresh].forEach(el=>el.addEventListener('input',refresh));
      city.addEventListener('change',()=>localStorage.setItem('msp_city',city.value));
      more.addEventListener('click',()=>{shown+=PAGE;render();});
      document.querySelector('#results-search').addEventListener('submit',e=>{e.preventDefault();const p=new URLSearchParams();if(query.value.trim())p.set('q',query.value.trim());if(city.value)p.set('city',city.value);history.replaceState(null,'','results.html'+(p.toString()?'?'+p:''));F.Recent.add(query.value);renderRecent(pick);refresh();});
      document.querySelector('#clear-filters').addEventListener('click',()=>{query.value='';city.value='';localStorage.removeItem('msp_city');min.value='';max.value='';category.value='';sort.value='asc';onlyFav.checked=false;clinicSel.value='';minRating.value='';onlyPartner.checked=false;onlyPriced.checked=false;onlyFresh.checked=false;history.replaceState(null,'','results.html');refresh();toast('Сүзгілер тазартылды');});
      document.querySelector('#compare-clear').addEventListener('click',()=>{selected.clear();render();});
      list.addEventListener('change',e=>{if(!e.target.matches('[data-id]'))return;const id=Number(e.target.dataset.id);if(e.target.checked){if(selected.size>=3){e.target.checked=false;toast('Ең көбі үш ұсынысты салыстыруға болады','error');return;}selected.add(id);}else selected.delete(id);updateBar();});
      const pick=q=>{query.value=q;F.Recent.add(q);renderRecent(pick);refresh();};
      renderRecent(pick);
      document.querySelector('#export').addEventListener('click',()=>{
        if(!current.length){toast('Жүктейтін нәтиже жоқ. Алдымен іздеу сүзгісін өзгертіңіз','error');return;}
        try{F.Csv.download(current);toast(`${current.length} жол CSV файлына сақталды`);}catch(e){toast('Файлды сақтау мүмкін болмады','error');}
      });
      list.addEventListener('click',async e=>{
        const b=e.target.closest('[data-fav]'); if(!b) return;
        const id=Number(b.dataset.fav), on=!favs.has(id); b.disabled=true;
        try{
          await F.Fav.set(id,on); on?favs.add(id):favs.delete(id);
          toast(on?'Таңдаулыға қосылды':'Таңдаулыдан алынды'); render();
        }catch(err){toast(err.message+'. Қайта көріңіз','error'); b.disabled=false;}
      });
      const dialog=document.querySelector('#compare-dialog');
      document.querySelector('#compare-btn').addEventListener('click',()=>{
        const chosen=d.offers.filter(o=>selected.has(o.id)), priced=chosen.filter(o=>!unknown(o)).map(o=>o.price), best=priced.length?Math.min(...priced):null;
        const diff=o=>{ if(unknown(o)||best==null) return '—'; if(o.price===best) return priced.length>1?'Ең арзан':'—'; const d=o.price-best; return `+${fmt(d)} (+${Math.round(d/best*100)}%)`; };
        const row=(k,v)=>`<div class="cmp-row"><dt>${k}</dt><dd>${v}</dd></div>`;
        document.querySelector('#compare-content').innerHTML=`<div class="comparison">${chosen.map(o=>{const c=CLINICS[o.clinic_key]||{}; return `<div class="${!unknown(o)&&o.price===best&&priced.length>1?'best':''}"><span>${escape(o.service)}</span><h3>${escape(o.clinic)}</h3><strong>${escape(price(o))}</strong><dl>`+
          row('Бағаны салыстыру',escape(diff(o)))+row('Рейтинг',stars(c.rating,c.reviews||0))+row('Қала',escape(o.city))+row('Мекенжай',escape(o.address||'—'))+row('Телефон',escape(o.phone||'—'))+
          row('Дәрігерлер',c.doctors?`${c.doctors} дәрігер`:'Көрсетілмеген')+row('Онлайн жазылу',c.partner?'Бар (серіктес клиника)':'Жоқ: клиникаға хабарласыңыз')+row('Баға түрі',escape({exact:'Нақты',from:'Бастап',range:'Аралық',promotion:'Акция',clarify:'Нақтылау керек'}[o.price_kind]||'—'))+
          row('Тексерілген күні',escape(when(o.checked_at)))+row('Жағдайы',escape(status(o)||'Өзекті'))+(o.note?row('Ескертпе',escape(o.note)):'')+
          `</dl><p class="cmp-links"><a href="${escape(o.source)}" target="_blank" rel="noopener noreferrer">Баға көзі ↗</a> · <a href="clinic.html?id=${encodeURIComponent(o.clinic_key)}">Клиника ↗</a>${c.partner?` · <a class="book-link" href="clinic.html?id=${encodeURIComponent(o.clinic_key)}#booking">Жазылу →</a>`:''}</p></div>`;}).join('')}</div>`;
        dialog.showModal();});
      document.querySelector('#close-dialog').addEventListener('click',()=>dialog.close()); render();
    } catch(e){renderError(list,e);}
  }
  async function initClinic(){
    const id=params.get('id');const services=document.querySelector('#clinic-services');
    if(!id){renderError(services,new Error('Клиника идентификаторы берілмеген'));return;}
    try{const d=await load('/api/clinic/'+encodeURIComponent(id)),c=d.clinic;
      document.querySelector('#clinic-name').textContent=c.name;document.querySelector('#clinic-city').textContent=c.city;
      document.querySelector('#clinic-address').textContent=[c.city,c.address].filter(Boolean).join(', ')||'Көрсетілмеген';document.querySelector('#clinic-phone').textContent=c.phone||'Көрсетілмеген';
      const a=document.querySelector('#clinic-website');a.href=c.website;a.textContent=c.website;document.querySelector('#clinic-checked').textContent=when(c.verified_at);
      document.querySelector('#clinic-note').textContent=c.note||'';
      if(window.MSPB2B) window.MSPB2B.clinicExtras(d,{escape,stars,when,load});
      document.querySelector('#clinic-metadata-source').href=c.metadata_source;
      services.innerHTML=d.offers.length?d.offers.map(o=>`<div class="service-line"><span>${escape(o.service)}<br><small class="muted">Тексерілді: ${when(o.checked_at)} · <a href="${escape(o.source)}" target="_blank" rel="noopener noreferrer">дереккөз</a><br>${escape(o.note||'')} ${escape(status(o))}</small></span><strong>${escape(price(o))}</strong></div>`).join(''):'<p class="muted">Расталған прайс деректері әзірге жоқ.</p>';
    }catch(e){renderError(services,e);}
  }
  if(page==='home')initHome(); if(page==='results')initResults(); if(page==='clinic')initClinic();
})();
