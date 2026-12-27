// For any clinic's own website pages (WEBSITE_PLAN.md م-٦; the first is
// growellclinic.com): reads what the
// clinic published and fills the places marked for it. Put on a page:
//
//   <script src="https://<the Worker's address>/site.js" defer></script>
//
// Loaded from the Worker, it talks to the Worker it came from; a copy kept
// on the site itself says where with data-api="https://<the Worker>".
//   <div data-pp="services"></div>   services | articles | videos | photos
//                                    | reviews | about | hours
//   <form data-pp-booking>…name, phone, wanted_date, message…</form>
//
// The language is the page's own (<html lang="en"> for English). Everything
// is put in as text: nothing the clinic typed is ever read as HTML.
(function () {
  'use strict';
  var me = document.currentScript;
  // data-api where the page says it; otherwise the Worker this script was
  // loaded from (`<script src="https://<Worker>/site.js">`).
  var FROM = '';
  try { FROM = me && me.src ? new URL(me.src).origin : ''; } catch (e) { FROM = ''; }
  var API = ((me && me.getAttribute('data-api')) || FROM).replace(/\/+$/, '');
  var EN = (document.documentElement.lang || '').toLowerCase().indexOf('en') === 0;
  var L = EN ? { sent: 'Your request arrived — the clinic will call you.', failed: 'It did not go through. Please call the clinic.', later: 'Too many requests — please try again later.', watch: 'Watch',
                 dep_h: 'To confirm the booking, pay a deposit of', dep_off: 'It comes off the visit.', insta: 'InstaPay', wallet: 'Wallet', to: 'In the name of',
                 copy: 'Copy', copied: 'Copied ✓', dep_note: 'Write the phone number you booked with in the transfer note. The clinic confirms the booking once the money arrives.' }
             : { sent: 'طلبك وصل — العيادة هتكلمك.', failed: 'الطلب ما وصلش. كلّم العيادة من فضلك.', later: 'طلبات كتير — جرّب كمان شوية.', watch: 'شوف الفيديو',
                 dep_h: 'علشان نأكد الحجز، ادفعوا عربون', dep_off: 'وبيتخصم من الكشف.', insta: 'إنستاباي', wallet: 'المحفظة', to: 'باسم',
                 copy: 'انسخ', copied: 'اتنسخ ✓', dep_note: 'اكتبوا رقم التليفون اللي حجزتوا بيه في ملاحظة التحويل، والعيادة هتأكد الحجز لما الفلوس توصل.' };
  var SITE = null;

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text) n.textContent = text;
    return n;
  }
  function pick(item, field) { return (EN ? item[field + '_en'] : item[field + '_ar']) || item[field + '_ar'] || item[field + '_en'] || ''; }
  function card(item, withBody) {
    var c = el('article', 'pp-card');
    c.appendChild(el('h3', '', pick(item, 'title')));
    if (withBody && pick(item, 'body')) pick(item, 'body').split(/\n+/).forEach(function (p) { c.appendChild(el('p', '', p)); });
    return c;
  }
  var DRAW = {
    services: function (s) { return (s.services || []).map(function (i) { return card(i, true); }); },
    articles: function (s) { return (s.articles || []).map(function (i) { return card(i, true); }); },
    videos: function (s) {
      return (s.videos || []).filter(function (v) { return /^https:\/\//.test(v.url || ''); }).map(function (v) {
        var c = card(v, false), a = el('a', 'pp-video', L.watch);
        a.href = v.url; a.target = '_blank'; a.rel = 'noopener noreferrer';
        c.appendChild(a); return c;
      });
    },
    photos: function (s) {
      return (s.photos || []).filter(function (p) { return /^data:image\/(png|jpeg|webp);base64,/.test(p.image || ''); }).map(function (p) {
        var f = el('figure', 'pp-photo'), img = el('img');
        img.src = p.image; img.alt = pick(p, 'title'); img.loading = 'lazy';
        f.appendChild(img);
        if (pick(p, 'title')) f.appendChild(el('figcaption', '', pick(p, 'title')));
        return f;
      });
    },
    reviews: function (s) {
      return (s.reviews || []).map(function (r) {
        var q = el('blockquote', 'pp-review');
        if (r.stars) q.appendChild(el('div', 'pp-stars', '★★★★★'.slice(0, r.stars)));
        q.appendChild(el('p', '', r.text || ''));
        q.appendChild(el('cite', '', r.name || ''));
        return q;
      });
    },
    about: function (s) { return pick(s.clinic || {}, 'about').split(/\n+/).filter(Boolean).map(function (p) { return el('p', '', p); }); },
    hours: function (s) { return pick(s.clinic || {}, 'hours').split(/\n+/).filter(Boolean).map(function (p) { return el('p', '', p); }); },
  };

  function fill(site) {
    document.querySelectorAll('[data-pp]').forEach(function (box) {
      var draw = DRAW[box.getAttribute('data-pp')];
      if (!draw) return;
      box.textContent = '';
      draw(site).forEach(function (n) { box.appendChild(n); });
    });
  }

  // ي-٥ — right after a booking arrives: how to pay the deposit, when the
  // clinic asks for one (the program publishes it with the site). Text only.
  // A plain look that works on any site; :where() keeps it weightless, so
  // the site's own rules for these classes always win.
  var DEP_CSS = ':where(.pp-deposit){border:1px dashed currentColor;border-radius:14px;padding:14px;margin-top:10px;display:grid;gap:8px}' +
    ':where(.pp-deposit) h4{margin:0;font-size:1.05em}:where(.pp-dep-off,.pp-dep-note){margin:0;font-size:.9em;opacity:.85}' +
    ':where(.pp-dep-line){display:grid;grid-template-columns:7em minmax(0,1fr) auto;align-items:center;gap:6px 10px;min-height:2.4em}' +
    ':where(.pp-dep-lab){opacity:.75;font-size:.9em}:where(.pp-dep-val){font-weight:700;text-align:start;overflow-wrap:break-word;min-width:0}' +
    ':where(.pp-dep-copy){font:inherit;cursor:pointer;padding:6px 14px;border-radius:10px;border:1.5px solid currentColor;background:transparent;color:inherit}' +
    '@media (max-width:559px){:where(.pp-dep-line){grid-template-columns:minmax(0,1fr) auto;row-gap:2px}:where(.pp-dep-lab){grid-column:1/-1}}';
  function depositBox(form) {
    var d = SITE && SITE.deposit, n = d ? Number(d.amount) : 0;
    if (!document.getElementById('pp-dep-css')) { var st = el('style'); st.id = 'pp-dep-css'; st.textContent = DEP_CSS; document.head.appendChild(st); }
    var old = form.querySelector('.pp-deposit'); if (old) old.remove();
    if (!d || !(n > 0) || !(d.instapay || d.wallet)) return;
    var box = el('div', 'pp-deposit');
    box.appendChild(el('h4', '', L.dep_h + ' ' + n.toLocaleString(EN ? 'en-GB' : 'ar-EG-u-nu-latn') + (EN ? ' EGP' : ' ج.م')));
    box.appendChild(el('p', 'pp-dep-off', L.dep_off));
    [['instapay', L.insta], ['wallet', L.wallet]].forEach(function (m) {
      var v = String(d[m[0]] || '').trim(); if (!v) return;
      var line = el('div', 'pp-dep-line'), b = el('button', 'pp-dep-copy', L.copy);
      line.appendChild(el('span', 'pp-dep-lab', m[1]));
      var val = el('span', 'pp-dep-val'), bd = el('bdi', '', v); bd.dir = 'ltr'; val.appendChild(bd); line.appendChild(val);
      b.type = 'button';
      b.addEventListener('click', function () {
        var done = function () { b.textContent = L.copied; setTimeout(function () { b.textContent = L.copy; }, 1800); };
        if (navigator.clipboard) navigator.clipboard.writeText(v).then(done, function () {}); else done();
      });
      line.appendChild(b); box.appendChild(line);
    });
    if (d.name) { var nm = el('div', 'pp-dep-line'); nm.appendChild(el('span', 'pp-dep-lab', L.to)); nm.appendChild(el('span', 'pp-dep-val', String(d.name))); box.appendChild(nm); }
    box.appendChild(el('p', 'pp-dep-note', L.dep_note));
    form.appendChild(box);
  }

  function booking(form) {
    form.addEventListener('submit', function (e) {
      e.preventDefault();
      var data = {}, out = form.querySelector('[data-pp-result]') || form.appendChild(el('p', 'pp-result'));
      ['name', 'phone', 'wanted_date', 'message', 'website'].forEach(function (k) {
        var f = form.elements[k]; data[k] = f ? f.value : '';
      });
      data.lang = EN ? 'en' : 'ar';
      fetch(API + '/api/booking', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) })
        .then(function (r) { out.textContent = r.ok ? L.sent : (r.status === 429 ? L.later : L.failed); if (r.ok) { form.reset(); depositBox(form); } })
        .catch(function () { out.textContent = L.failed; });
    });
  }

  if (!API) return;
  document.querySelectorAll('form[data-pp-booking]').forEach(booking);
  fetch(API + '/api/site').then(function (r) { return r.ok ? r.json() : null; }).then(function (s) { if (s) { SITE = s; fill(s); } }).catch(function () {});
})();
