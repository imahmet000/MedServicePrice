/* Practice 11: clinic page extras (doctors, booking, reviews), «My appointments» and the partner cabinet.
   window.MSPB2B.clinicExtras(data, helpers) is called by app.js after the clinic page has loaded. */
(function () {
  'use strict';
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const $ = (s, r = document) => r.querySelector(s);
  const toast = (m, t) => window.MSP && window.MSP.toast(m, t);
  const TZ = 'Asia/Almaty';
  const dayKey = iso => new Date(iso).toLocaleDateString('sv-SE', {timeZone: TZ});
  const MONTHS = ['қаңтар','ақпан','наурыз','сәуір','мамыр','маусым','шілде','тамыз','қыркүйек','қазан','қараша','желтоқсан'], DAYS = ['жс','дс','сс','ср','бс','жм','сб'];
  const dayLabel = iso => { const [y, m, d] = dayKey(iso).split('-').map(Number); return `${d} ${MONTHS[m - 1]}, ${DAYS[new Date(Date.UTC(y, m - 1, d)).getUTCDay()]}`; };
  const hhmm = iso => new Date(iso).toLocaleTimeString('en-GB', {timeZone: TZ, hour: '2-digit', minute: '2-digit', hour12: false});
  const fullDate = iso => `${dayLabel(iso)}, ${hhmm(iso)}`;
  const stars = (r, n) => r == null ? '<span class="rating none">Пікір жоқ</span>' : `<span class="rating"><span class="stars" aria-hidden="true">${'★'.repeat(Math.round(r))}${'☆'.repeat(5 - Math.round(r))}</span> <b>${String(r).replace('.', ',')}</b>${n === '' ? '' : ` <small>(${n})</small>`}</span>`;
  const STATUS = {pending: 'Растауды күтуде', confirmed: 'Расталды', cancelled: 'Бас тартылды', completed: 'Өтті'};
  async function api(path, body) {
    const opts = body === undefined ? {headers: {Accept: 'application/json'}} : {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)};
    const r = await fetch(path, opts); let d = {};
    try { d = await r.json(); } catch (_) { /* non-JSON error page */ }
    if (r.status === 401) { location.assign('/login.html'); throw new Error('Кіру қажет'); }
    if (!r.ok) throw new Error(d.error || 'Сервер қатесі');
    return d;
  }
  const groupBy = (items, keyFn) => items.reduce((m, x) => { (m[keyFn(x)] = m[keyFn(x)] || []).push(x); return m; }, {});

  /* ---------------- clinic page ---------------- */
  async function clinicExtras(d, h) {
    const c = d.clinic, box = $('#b2b-extra'); if (!box) return;
    $('#clinic-meta').innerHTML = `${stars(c.rating, c.reviews)} ${c.partner ? '<span class="badge partner">Серіктес · онлайн жазылу</span>' : ''}${c.demo ? '<span class="badge demo">ДЕМО</span>' : ''}`;
    const me = await api('/api/me').catch(() => ({}));
    const own = me.role === 'partner' && me.clinic_key === c.source_key;
    box.innerHTML = `
      ${c.demo ? '<div class="demo-banner" role="note">ДЕМО: бұл ойдан шығарылған клиника. Дәрігерлер мен бағалар нақты емес, онлайн жазылуды көрсету үшін жасалған.</div>' : ''}
      ${c.description || c.working_hours ? `<section class="panel"><h2>Клиника туралы</h2>${c.description ? `<p>${esc(c.description)}</p>` : ''}${c.working_hours ? `<p><strong>Жұмыс уақыты:</strong> ${esc(c.working_hours)}</p>` : ''}</section>` : ''}
      <section class="panel" id="doctors-section"><h2>Дәрігерлер</h2><div id="doctor-list"></div></section>
      ${c.partner ? '<section class="panel" id="booking"><h2>Онлайн жазылу</h2><div id="booking-body"></div></section>' : '<section class="panel"><h2>Онлайн жазылу</h2><p class="muted">Бұл клиника әлі серіктес емес: жазылу үшін клиникаға телефон арқылы хабарласыңыз.</p></section>'}
      <section class="panel" id="reviews-section"><h2>Рейтинг және пікірлер</h2><div id="reviews-body"></div></section>`;
    // doctors
    const list = $('#doctor-list');
    list.innerHTML = d.doctors.length ? `<div class="doctor-grid">${d.doctors.map(x => `<article class="doctor"><div class="avatar" aria-hidden="true">${esc(x.name.trim()[0] || '?')}</div><div><h3>${esc(x.name)}</h3><p class="spec">${esc(x.specialty)} · ${x.experience} жыл тәжірибе</p>${stars(x.rating, x.reviews)}${x.bio ? `<p class="muted">${esc(x.bio)}</p>` : ''}${c.partner && !own ? `<button type="button" class="btn outline small" data-pick="${x.id}">Жазылу</button>` : ''}</div></article>`).join('')}</div>` :
      '<p class="muted">Дәрігерлер туралы ақпарат әзірге енгізілмеген. Дәрігер профилін тек серіктес клиника өзі қосады.</p>';
    if (c.partner) bookingUI(d, own, me, h);
    reviewsUI(d, own, h);
    list.addEventListener('click', e => { const b = e.target.closest('[data-pick]'); if (!b) return; const sel = $('#book-doctor'); if (sel) { sel.value = b.dataset.pick; sel.dispatchEvent(new Event('change')); $('#booking').scrollIntoView({behavior: 'smooth'}); } });
    if (location.hash === '#booking' && $('#booking')) $('#booking').scrollIntoView();
  }

  function bookingUI(d, own, me, h) {
    const body = $('#booking-body');
    if (own) { body.innerHTML = '<p class="muted">Бұл — сіздің клиникаңыз. Кестені <a href="cabinet.html">кабинетте</a> басқарыңыз.</p>'; return; }
    if (!d.doctors.length) { body.innerHTML = '<p class="muted">Серіктес клиника әлі дәрігерлерді қоспаған.</p>'; return; }
    const services = [...new Set(d.offers.map(o => o.service))].slice(0, 200);
    body.innerHTML = `<form id="book-form" class="form-grid"><label>Дәрігер<select id="book-doctor" required><option value="">Таңдаңыз</option>${d.doctors.map(x => `<option value="${x.id}">${esc(x.name)} — ${esc(x.specialty)}</option>`).join('')}</select></label>
      <label>Қызмет<select id="book-service"><option value="">Көрсетілмеген / кеңес</option>${services.map(s => `<option>${esc(s)}</option>`).join('')}</select></label>
      <fieldset class="wide"><legend>Бос уақыт (Астана уақыты)</legend><div id="slot-picker" class="slot-picker"><p class="muted">Алдымен дәрігерді таңдаңыз.</p></div></fieldset>
      <label>Телефон<input id="book-phone" required maxlength="20" inputmode="tel" value="${esc(me.phone || '')}" placeholder="+7 777 123 45 67"></label>
      <label class="wide">Түсініктеме (міндетті емес)<textarea id="book-comment" maxlength="500" rows="2"></textarea></label>
      <p class="form-error" id="book-error" role="alert"></p><button class="btn primary" type="submit" id="book-submit" disabled>Жазылу</button></form><div id="book-done" hidden></div>`;
    let slotId = null;
    const picker = $('#slot-picker'), submit = $('#book-submit'), err = $('#book-error');
    $('#book-doctor').addEventListener('change', async e => {
      slotId = null; submit.disabled = true; err.textContent = '';
      if (!e.target.value) { picker.innerHTML = '<p class="muted">Алдымен дәрігерді таңдаңыз.</p>'; return; }
      picker.innerHTML = '<p class="loading">Жүктелуде…</p>';
      try {
        const {slots} = await api('/api/slots?doctor_id=' + encodeURIComponent(e.target.value));
        if (!slots.length) { picker.innerHTML = '<p class="muted">Алдағы 14 күнде бос уақыт жоқ. Басқа дәрігерді таңдаңыз немесе клиникаға хабарласыңыз.</p>'; return; }
        const days = groupBy(slots, s => dayKey(s.starts_at));
        picker.innerHTML = Object.values(days).map(g => `<div class="slot-day"><strong>${esc(dayLabel(g[0].starts_at))}</strong><div>${g.map(s => `<button type="button" class="slot" data-slot="${s.id}">${hhmm(s.starts_at)}</button>`).join('')}</div></div>`).join('');
      } catch (ex) { picker.innerHTML = `<p class="form-error">${esc(ex.message)}</p>`; }
    });
    picker.addEventListener('click', e => {
      const b = e.target.closest('[data-slot]'); if (!b) return;
      picker.querySelectorAll('.slot.on').forEach(x => x.classList.remove('on')); b.classList.add('on'); slotId = Number(b.dataset.slot); submit.disabled = false;
    });
    $('#book-form').addEventListener('submit', async e => {
      e.preventDefault(); err.textContent = ''; if (!slotId) { err.textContent = 'Бос уақытты таңдаңыз'; return; }
      submit.disabled = true;
      try {
        const r = await api('/api/appointments/book', {slot_id: slotId, service: $('#book-service').value, comment: $('#book-comment').value, phone: $('#book-phone').value.trim()});
        $('#book-form').hidden = true; const done = $('#book-done'); done.hidden = false;
        done.innerHTML = `<div class="success-box"><h3>Жазылым жіберілді</h3><p>Уақыты: <strong>${esc(fullDate(r.starts_at))}</strong>. Клиника жазылымды растайды; күйін <a href="appointments.html">«Жазылымдарым»</a> бетінен көресіз.</p><p class="muted">Бұл — оқу жобасы: нақты клиникамен келісім жасалмаған болса, емделуге бару үшін клиникаға телефон арқылы да нақтылаңыз.</p></div>`;
        toast('Жазылым жіберілді');
      } catch (ex) {
        err.textContent = ex.message; submit.disabled = false;
        if (/басқа адам/.test(ex.message)) $('#book-doctor').dispatchEvent(new Event('change'));
      }
    });
  }

  function reviewsUI(d, own, h) {
    const body = $('#reviews-body'), c = d.clinic;
    const clinicRev = d.reviews.filter(r => r.doctor_id == null), counts = [5, 4, 3, 2, 1].map(n => clinicRev.filter(r => r.rating === n).length);
    const summary = `<div class="rating-summary"><div class="big">${c.rating == null ? '—' : String(c.rating).replace('.', ',')}</div><div>${stars(c.rating, c.reviews)}<p class="muted">Клиника бойынша ${c.reviews} баға</p></div><div class="bars">${[5,4,3,2,1].map((n, i) => `<div class="bar"><span>${n} ★</span><progress max="${Math.max(1, c.reviews)}" value="${counts[i]}"></progress><span>${counts[i]}</span></div>`).join('')}</div></div>`;
    const mineAll = d.reviews.filter(r => r.mine);
    const form = own ? '<p class="muted">Өз клиникаңызға пікір қалдыруға болмайды.</p>' : `<form id="review-form" class="form-grid review-form"><h3>Пікір қалдыру</h3>
      <label>Нені бағалайсыз?<select id="rv-target"><option value="">Клиниканы</option>${d.doctors.map(x => `<option value="${x.id}">Дәрігер: ${esc(x.name)}</option>`).join('')}</select></label>
      <fieldset class="rate-input"><legend>Баға</legend>${[5,4,3,2,1].map(n => `<input type="radio" name="rating" id="rt${n}" value="${n}"><label for="rt${n}" title="${n}">★</label>`).join('')}</fieldset>
      <label class="wide">Пікір (міндетті емес)<textarea id="rv-text" maxlength="800" rows="3" placeholder="Қызмет сапасы, күту уақыты, қарым-қатынас…"></textarea></label>
      <p class="form-error" id="rv-error" role="alert"></p><button class="btn primary" type="submit">Жіберу</button><small class="muted">Бір нысанға бір пікір: қайта жіберсеңіз, ол жаңартылады. Тек шынайы тәжірибеңізді жазыңыз.</small></form>`;
    const items = d.reviews.length ? d.reviews.map(r => `<article class="review"><div class="review-head"><strong>${esc(r.author)}</strong> ${stars(r.rating, '')}<span class="muted">${esc(r.doctor ? 'Дәрігер: ' + r.doctor : 'Клиника')} · ${h.when(r.created_at)}</span>${r.mine ? `<button type="button" class="linklike" data-del="${r.doctor_id ?? ''}">Жою</button>` : ''}</div>${r.comment ? `<p>${esc(r.comment)}</p>` : ''}</article>`).join('') : '<p class="muted">Әзірге пікір жоқ. Бірінші болып қалдырыңыз.</p>';
    body.innerHTML = summary + form + `<div class="review-list">${items}</div>`;
    const refresh = async () => clinicExtras(await h.load('/api/clinic/' + encodeURIComponent(c.source_key)), h);
    const f = $('#review-form');
    if (f) {
      const target = $('#rv-target'), text = $('#rv-text');
      const fill = () => { const m = mineAll.find(r => String(r.doctor_id ?? '') === target.value); f.querySelectorAll('[name=rating]').forEach(i => i.checked = !!m && Number(i.value) === m.rating); text.value = m ? m.comment : ''; };
      target.addEventListener('change', fill); fill();
      f.addEventListener('submit', async e => {
        e.preventDefault(); const err = $('#rv-error'); err.textContent = '';
        const rating = f.querySelector('[name=rating]:checked'); if (!rating) { err.textContent = 'Жұлдызшамен баға беріңіз'; return; }
        try { await api('/api/reviews/save', {clinic_key: c.source_key, doctor_id: target.value ? Number(target.value) : null, rating: Number(rating.value), comment: text.value}); toast('Пікір сақталды'); await refresh(); }
        catch (ex) { err.textContent = ex.message; }
      });
    }
    body.addEventListener('click', async e => {
      const b = e.target.closest('[data-del]'); if (!b || !confirm('Пікірді жою керек пе?')) return;
      try { await api('/api/reviews/delete', {clinic_key: c.source_key, doctor_id: b.dataset.del ? Number(b.dataset.del) : null}); toast('Пікір жойылды'); await refresh(); }
      catch (ex) { toast(ex.message, 'error'); }
    });
  }

  /* ---------------- my appointments ---------------- */
  async function initAppointments() {
    const box = $('#appointments-list');
    async function draw() {
      try {
        const {appointments} = await api('/api/appointments');
        box.innerHTML = appointments.length ? appointments.map(a => `<article class="appt ${a.status}"><div><span class="chip-status ${a.status}">${STATUS[a.status]}</span><h3>${esc(fullDate(a.starts_at))}</h3><p><a href="clinic.html?id=${encodeURIComponent(a.clinic_key)}">${esc(a.clinic)}</a> · ${esc(a.address || '')}</p><p>${esc(a.doctor)} — ${esc(a.specialty)}${a.service ? ' · ' + esc(a.service) : ''}</p>${a.phone ? `<p class="muted">☎ ${esc(a.phone)}</p>` : ''}</div>${a.upcoming && (a.status === 'pending' || a.status === 'confirmed') ? `<button type="button" class="btn outline small" data-cancel="${a.id}">Бас тарту</button>` : ''}</article>`).join('') :
          '<div class="empty"><strong>Жазылым жоқ</strong><p>Серіктес клиникадағы дәрігерге жазылу үшін <a href="results.html">іздеуде</a> «Тек онлайн жазылу бар клиникалар» сүзгісін қосыңыз.</p></div>';
      } catch (ex) { box.innerHTML = `<div class="empty"><strong>Жүктеу мүмкін болмады</strong><p>${esc(ex.message)}</p></div>`; }
    }
    box.addEventListener('click', async e => {
      const b = e.target.closest('[data-cancel]'); if (!b || !confirm('Жазылымнан бас тарту керек пе?')) return;
      b.disabled = true;
      try { await api('/api/appointments/cancel', {id: Number(b.dataset.cancel)}); toast('Жазылымнан бас тартылды'); draw(); } catch (ex) { toast(ex.message, 'error'); b.disabled = false; }
    });
    draw();
  }

  /* ---------------- partner cabinet ---------------- */
  async function initCabinet() {
    let data;
    async function load() {
      try { data = await api('/api/partner/overview'); } catch (ex) {
        $('#pane-appts').innerHTML = `<div class="empty"><strong>Кабинет қолжетімсіз</strong><p>${esc(ex.message)}. Серіктес аккаунтымен кіріңіз немесе <a href="partners.html">өтінім қалдырыңыз</a>.</p></div>`;
        document.querySelectorAll('.tabpane:not(#pane-appts),.tabs').forEach(x => x.hidden = true); return false;
      }
      return true;
    }
    function draw() {
      $('#cab-title').textContent = data.clinic.name; $('#cab-sub').innerHTML = `${esc(data.clinic.city)} · <a href="clinic.html?id=${encodeURIComponent(data.clinic.key)}">Клиника беті ↗</a>${data.clinic.is_demo ? ' · <span class="badge demo">ДЕМО</span>' : ''}`;
      const acts = {pending: [['confirmed', 'Растау'], ['cancelled', 'Бас тарту']], confirmed: [['completed', 'Өтті'], ['cancelled', 'Бас тарту']]};
      $('#cab-appts').innerHTML = data.appointments.length ? `<div class="table-wrap"><table class="data"><thead><tr><th>Уақыты</th><th>Пациент</th><th>Дәрігер</th><th>Қызмет</th><th>Күйі</th><th></th></tr></thead><tbody>${data.appointments.map(a => `<tr><td>${esc(fullDate(a.starts_at))}</td><td>${esc(a.patient)}<br><small>${esc(a.phone)}</small>${a.comment ? `<br><small class="muted">${esc(a.comment)}</small>` : ''}</td><td>${esc(a.doctor)}</td><td>${esc(a.service || '—')}</td><td><span class="chip-status ${a.status}">${STATUS[a.status]}</span></td><td class="actions">${(acts[a.status] || []).map(([s, t]) => `<button type="button" class="btn outline small" data-st="${s}" data-id="${a.id}">${t}</button>`).join('')}</td></tr>`).join('')}</tbody></table></div>` : '<p class="muted">Жазылым әзірге жоқ.</p>';
      $('#cab-doctors').innerHTML = data.doctors.length ? `<div class="table-wrap"><table class="data"><thead><tr><th>Дәрігер</th><th>Мамандық</th><th>Тәжірибе</th><th>Рейтинг</th><th>Күйі</th><th></th></tr></thead><tbody>${data.doctors.map(x => `<tr><td>${esc(x.name)}</td><td>${esc(x.specialty)}</td><td>${x.experience} жыл</td><td>${stars(x.rating, x.reviews)}</td><td>${x.active ? 'Қабылдауда' : 'Өшірулі'}</td><td class="actions"><button type="button" class="btn outline small" data-active="${x.active ? 0 : 1}" data-id="${x.id}">${x.active ? 'Өшіру' : 'Қосу'}</button></td></tr>`).join('')}</tbody></table></div>` : '<p class="muted">Дәрігер әлі қосылмаған.</p>';
      const active = data.doctors.filter(x => x.active);
      $('#slot-doctor').innerHTML = active.map(x => `<option value="${x.id}">${esc(x.name)}</option>`).join('') || '<option value="">Алдымен дәрігер қосыңыз</option>';
      const byDoc = groupBy(data.slots, s => s.doctor_id);
      $('#cab-slots').innerHTML = Object.keys(byDoc).length ? Object.entries(byDoc).map(([id, ss]) => { const doc = data.doctors.find(x => String(x.id) === id);
        return `<div class="slot-block"><h4>${esc(doc ? doc.name : '')}</h4>${Object.values(groupBy(ss, s => dayKey(s.starts_at))).map(g => `<div class="slot-day"><strong>${esc(dayLabel(g[0].starts_at))}</strong><div>${g.map(s => s.booked ? `<span class="slot booked" title="Брондалған">${hhmm(s.starts_at)}</span>` : `<button type="button" class="slot" data-rm="${s.id}" title="Өшіру">${hhmm(s.starts_at)} ×</button>`).join('')}</div></div>`).join('')}</div>`; }).join('') : '<p class="muted">Алдағы уақыттар жоспарланбаған.</p>';
    }
    if (!(await load())) return;
    // time grid and date limits
    const grid = $('#time-grid'); const times = []; for (let h = 8; h < 20; h++) for (const m of ['00', '30']) times.push(String(h).padStart(2, '0') + ':' + m);
    grid.innerHTML = times.map(t => `<label class="time-opt"><input type="checkbox" value="${t}"><span>${t}</span></label>`).join('');
    const date = $('#slot-date'); const today = new Date().toLocaleDateString('sv-SE', {timeZone: TZ}); date.min = today; date.value = today;
    draw();
    document.querySelectorAll('.tab').forEach(t => t.addEventListener('click', () => {
      document.querySelectorAll('.tab').forEach(x => x.classList.toggle('active', x === t));
      document.querySelectorAll('.tabpane').forEach(p => p.hidden = p.id !== 'pane-' + t.dataset.tab);
    }));
    const act = async (path, body, okMsg) => { try { await api(path, body); toast(okMsg); data = await api('/api/partner/overview'); draw(); } catch (ex) { toast(ex.message, 'error'); } };
    $('#cab-appts').addEventListener('click', e => { const b = e.target.closest('[data-st]'); if (b) act('/api/partner/appointment/status', {id: Number(b.dataset.id), status: b.dataset.st}, 'Күйі жаңартылды'); });
    $('#cab-doctors').addEventListener('click', e => { const b = e.target.closest('[data-active]'); if (b) act('/api/partner/doctor/active', {id: Number(b.dataset.id), active: b.dataset.active === '1'}, 'Дәрігер күйі өзгерді'); });
    $('#cab-slots').addEventListener('click', e => { const b = e.target.closest('[data-rm]'); if (b) act('/api/partner/slots/remove', {id: Number(b.dataset.rm)}, 'Уақыт өшірілді'); });
    $('#doctor-form').addEventListener('submit', async e => {
      e.preventDefault(); const f = e.target, err = $('#doctor-error'); err.textContent = '';
      try { await api('/api/partner/doctor/add', {full_name: f.full_name.value, specialty: f.specialty.value, experience_years: Number(f.experience_years.value || 0), bio: f.bio.value}); f.reset(); toast('Дәрігер қосылды'); data = await api('/api/partner/overview'); draw(); }
      catch (ex) { err.textContent = ex.message; }
    });
    $('#slots-form').addEventListener('submit', async e => {
      e.preventDefault(); const f = e.target, err = $('#slots-error'); err.textContent = '';
      const chosen = [...grid.querySelectorAll('input:checked')].map(i => i.value);
      if (!f.doctor_id.value) { err.textContent = 'Алдымен дәрігер қосыңыз'; return; }
      if (!chosen.length) { err.textContent = 'Кемінде бір уақытты белгілеңіз'; return; }
      try { const r = await api('/api/partner/slots/add', {doctor_id: Number(f.doctor_id.value), date: f.date.value, times: chosen, duration: Number(f.duration.value)}); toast(`${r.added} жаңа уақыт қосылды`); data = await api('/api/partner/overview'); draw(); }
      catch (ex) { err.textContent = ex.message; }
    });
  }

  window.MSPB2B = {clinicExtras};
  const page = document.body.dataset.page;
  if (page === 'appointments') initAppointments();
  if (page === 'cabinet') initCabinet();
})();
