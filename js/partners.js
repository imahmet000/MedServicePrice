/* Public B2B page: the partnership application form (no login needed). */
(function () {
  'use strict';
  const form = document.querySelector('#apply-form'); if (!form) return;
  const err = document.querySelector('#apply-error'), ok = document.querySelector('#apply-ok');
  const phoneOk = v => /^\+?[0-9 ()-]{7,20}$/.test(v) && (v.match(/\d/g) || []).length >= 7;
  form.addEventListener('submit', async e => {
    e.preventDefault(); err.textContent = ''; ok.hidden = true;
    const data = Object.fromEntries(new FormData(form).entries());
    for (const k of Object.keys(data)) data[k] = String(data[k]).trim();
    if (data.clinic_name.length < 2 || data.city.length < 2 || data.contact_name.length < 2) { err.textContent = 'Клиника атауын, қаланы және байланыс тұлғасын толтырыңыз'; return; }
    if (!phoneOk(data.phone)) { err.textContent = 'Телефон пішімі: +7 777 123 45 67'; return; }
    if (!/^[^@\s]+@[^@\s]+\.[^@\s.]{2,}$/.test(data.email)) { err.textContent = 'Email пішімі дұрыс емес'; return; }
    const btn = form.querySelector('button[type=submit]'); btn.disabled = true;
    try {
      const r = await fetch('/api/partner/apply', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(data)});
      const d = await r.json().catch(() => ({}));
      if (!r.ok) { err.textContent = d.error || 'Қате пайда болды. Кейінірек қайталаңыз'; return; }
      form.reset(); ok.textContent = 'Өтінім қабылданды. Біз көрсетілген телефон немесе email арқылы сізбен байланысамыз.'; ok.hidden = false;
    } catch (_) { err.textContent = 'Серверге қосылу мүмкін болмады. Кейінірек қайталаңыз'; }
    finally { btn.disabled = false; }
  });
})();
