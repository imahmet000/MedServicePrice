/* Practice 9: additional features, kept apart from the core catalogue code (app.js).
   window.MSPFeatures = { Recent, Csv, Fav }
   Recent.get()/add(q)/clear()  - last searches in localStorage (max 5, damaged storage is ignored)
   Csv.build(offers)/download(offers) - spreadsheet export of the offers on screen
   Fav.ids()/set(id,on)         - favourite offers stored on the server (per user)  */
(function () {
  'use strict';
  const KEY = 'msp_recent', MAX = 5;
  const lower = s => s.toLocaleLowerCase('kk-KZ');

  const Recent = {
    get() {
      try {
        const v = JSON.parse(localStorage.getItem(KEY) || '[]');
        return Array.isArray(v) ? v.filter(x => typeof x === 'string' && x.length >= 2 && x.length <= 80).slice(0, MAX) : [];
      } catch (_) { return []; }
    },
    add(q) {
      q = String(q || '').trim().replace(/\s+/g, ' ');
      if (q.length < 2 || q.length > 80) return this.get();
      const list = [q, ...this.get().filter(x => lower(x) !== lower(q))].slice(0, MAX);
      try { localStorage.setItem(KEY, JSON.stringify(list)); } catch (_) { /* private mode: just skip */ }
      return list;
    },
    clear() { try { localStorage.removeItem(KEY); } catch (_) { /* ignore */ } }
  };

  const KINDS = {exact: 'Нақты', from: 'Бастап', range: 'Аралық', promotion: 'Акция', clarify: 'Нақтылау керек'};
  const HEAD = ['Қызмет', 'Клиника', 'Қала', 'Мекенжай', 'Баға, KZT', 'Ең жоғары баға, KZT', 'Баға түрі', 'Тексерілген күні', 'Дереккөз'];
  const date = v => { const d = new Date(v), p = n => String(n).padStart(2, '0'); return isNaN(d) ? '' : `${p(d.getDate())}.${p(d.getMonth() + 1)}.${d.getFullYear()}`; };
  // A cell that starts with = + - @ would be run as a formula by Excel: prefix an apostrophe.
  const cell = v => { let s = v == null ? '' : String(v); if (/^[=+\-@\t\r]/.test(s)) s = "'" + s; return '"' + s.replace(/"/g, '""') + '"'; };
  const Csv = {
    build(offers) {
      const rows = offers.map(o => [o.service, o.clinic, o.city, o.address, o.price ? o.price : '', o.price_max || '',
        KINDS[o.price_kind] || '', date(o.checked_at), o.source]);
      // BOM so that Excel reads UTF-8 (Kazakh letters); semicolon is the Excel separator for kk/ru locales
      return '﻿' + [HEAD, ...rows].map(r => r.map(cell).join(';')).join('\r\n') + '\r\n';
    },
    download(offers) {
      const blob = new Blob([this.build(offers)], {type: 'text/csv;charset=utf-8'});
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = 'medserviceprice_' + new Date().toISOString().slice(0, 10) + '.csv';
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    }
  };

  async function call(path, options) {
    const r = await fetch(path, options);
    let data = {};
    try { data = await r.json(); } catch (_) { /* non-JSON error page */ }
    if (r.status === 401) { location.assign('/login.html'); throw new Error('Кіру қажет'); }
    if (!r.ok) throw new Error(data.error || 'Сервер қатесі');
    return data;
  }
  const Fav = {
    ids: () => call('/api/favorites').then(d => d.ids),
    set: (id, on) => call('/api/favorites/' + (on ? 'add' : 'remove'),
      {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({offer_id: id})})
  };
  window.MSPFeatures = {Recent, Csv, Fav};
})();
