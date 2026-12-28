// For any clinic's own website pages (WEBSITE_PLAN.md م-٦; the first is
// growellclinic.com): reads what the
// clinic published and fills the places marked for it. Put on a page:
//
//   <script src="https://<the Worker's address>/site.js" defer></script>
//
// Loaded from the Worker, it talks to the Worker it came from; a copy kept
// on the site itself says where with data-api="https://<the Worker>".
//   <div data-pp="services"></div>   services | articles | videos | photos
//                                    | reviews | about | hours | season
//
// The look the clinic picked in «إدارة موقعك» (template, colour, corners,
// movement) dresses these boxes; "site" leaves them to the page's own style.
// A season greeting shows in [data-pp="season"], or at the top of the page,
// only between its dates.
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
                 copy: 'Copy', copied: 'Copied ✓', isnew: 'New', pick_d: 'Choose a day', pick_t: 'Choose a time', left: 'left', full: 'Full', open_day: 'Open', taken: 'That place was just taken — please choose another.', no_free: 'No free places in the coming days — please call the clinic.', must: 'Choose a day first.', must_t: 'Choose a time first.', credit1: 'PediaPro · Developed by Eng. Mohamed Khafaga', credit2: '© 2026 Eng. Mohamed Khafaga · All rights reserved · Protected under Egyptian Law No. 82 of 2002.', dep_note: 'Write the phone number you booked with in the transfer note. The clinic confirms the booking once the money arrives.' }
             : { sent: 'طلبك وصل — العيادة هتكلمك.', failed: 'الطلب ما وصلش. كلّم العيادة من فضلك.', later: 'طلبات كتير — جرّب كمان شوية.', watch: 'شوف الفيديو',
                 dep_h: 'علشان نأكد الحجز، ادفعوا عربون', dep_off: 'وبيتخصم من الكشف.', insta: 'إنستاباي', wallet: 'المحفظة', to: 'باسم',
                 copy: 'انسخ', copied: 'اتنسخ ✓', isnew: 'جديد', pick_d: 'اختار اليوم', pick_t: 'اختار المعاد', left: 'فاضل', full: 'كامل', open_day: 'مفتوح', taken: 'المكان ده لسه متحجز حالاً — اختار غيره من فضلك.', no_free: 'مفيش أماكن فاضية في الأيام الجاية — كلّم العيادة من فضلك.', must: 'اختار اليوم الأول.', must_t: 'اختار المعاد الأول.', credit1: 'برنامج PediaPro · تطوير Eng. Mohamed Khafaga', credit2: '© 2026 Eng. Mohamed Khafaga · جميع الحقوق محفوظة · محمي بموجب القانون المصري رقم 82 لسنة 2002.', dep_note: 'اكتبوا رقم التليفون اللي حجزتوا بيه في ملاحظة التحويل، والعيادة هتأكد الحجز لما الفلوس توصل.' };
  var SITE = null;
  // «إدارة موقعك»'s live preview hands the site over instead of the Worker.
  var PREVIEW = window.PP_PREVIEW || null;
  var T = EN ? { closed: 'Closed', openNow: 'Open now', closedNow: 'Closed now', today: 'Today', am: 'AM', pm: 'PM', hide: 'Close',
                 days: { sat: 'Saturday', sun: 'Sunday', mon: 'Monday', tue: 'Tuesday', wed: 'Wednesday', thu: 'Thursday', fri: 'Friday' } }
             : { closed: 'مغلق', openNow: 'مفتوح الآن', closedNow: 'مغلق الآن', today: 'اليوم', am: 'ص', pm: 'م', hide: 'إغلاق',
                 days: { sat: 'السبت', sun: 'الأحد', mon: 'الاثنين', tue: 'الثلاثاء', wed: 'الأربعاء', thu: 'الخميس', fri: 'الجمعة' } };
  var DAYS = ['sat', 'sun', 'mon', 'tue', 'wed', 'thu', 'fri'];
  var JS_DAY = ['sun', 'mon', 'tue', 'wed', 'thu', 'fri', 'sat'];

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
  // An article: its picture on top, «جديد» for its first two weeks, its date.
  function article(item) {
    var c = el('article', 'pp-card pp-art');
    if (/^data:image\/(png|jpeg|webp);base64,/.test(item.image || '')) {
      var img = el('img', 'pp-art-img'); img.src = item.image; img.alt = pick(item, 'title'); img.loading = 'lazy';
      c.appendChild(img);
    }
    var h = el('h3', '', pick(item, 'title'));
    if (item['new']) h.appendChild(el('span', 'pp-new', L.isnew));
    c.appendChild(h);
    if (/^\d{4}-\d{2}-\d{2}$/.test(item.date || '')) {
      var d = new Date(item.date + 'T12:00:00');
      c.appendChild(el('time', 'pp-art-date', d.toLocaleDateString(EN ? 'en-GB' : 'ar-EG-u-nu-latn', { day: 'numeric', month: 'long', year: 'numeric' })));
    }
    if (pick(item, 'body')) pick(item, 'body').split(/\n+/).forEach(function (p) { c.appendChild(el('p', '', p)); });
    return c;
  }
  var DRAW = {
    services: function (s) { return (s.services || []).map(function (i) { return card(i, true); }); },
    articles: function (s) { return (s.articles || []).map(article); },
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
    hours: function (s) {
      var note = pick(s.clinic || {}, 'hours').split(/\n+/).filter(Boolean).map(function (p) { return el('p', 'pp-hours-note', p); });
      return s.hours_table ? [hoursTable(s.hours_table)].concat(note) : note;
    },
    season: function () { return []; },
  };

  // م-١٥ — the week, today marked, and whether the clinic is open right now.
  function clock(t) {
    var h = +t.slice(0, 2), m = t.slice(3, 5), pm = h >= 12, h12 = h % 12 || 12;
    return h12 + ':' + m + ' ' + (pm ? T.pm : T.am);
  }
  function mins(t) { return t ? (+t.slice(0, 2)) * 60 + (+t.slice(3, 5)) : -1; }
  function openAt(d, at) {
    if (!d || !d.open) return false;
    var spans = [[d.from, d.to], [d.from2, d.to2]];
    return spans.some(function (p) {
      if (!p[0] || !p[1]) return false;
      var a = mins(p[0]), b = mins(p[1]);
      return b > a ? (at >= a && at < b) : (at >= a || at < b);   // past midnight
    });
  }
  function hoursTable(tb) {
    var now = new Date(), today = JS_DAY[now.getDay()], at = now.getHours() * 60 + now.getMinutes();
    var wrap = el('div', 'pp-hours'), open = openAt(tb[today], at);
    wrap.appendChild(el('span', 'pp-now ' + (open ? 'pp-now-open' : 'pp-now-closed'), open ? T.openNow : T.closedNow));
    var table = el('table', 'pp-hours-table');
    DAYS.forEach(function (k) {
      var d = tb[k] || {}, tr = el('tr', k === today ? 'pp-today' : '');
      var th = el('th', '', T.days[k]);
      if (k === today) th.appendChild(el('small', 'pp-today-tag', T.today));
      tr.appendChild(th);
      var td = el('td', '');
      if (!d.open) td.textContent = T.closed;
      else {
        var parts = [[d.from, d.to], [d.from2, d.to2]].filter(function (p) { return p[0] && p[1]; });
        parts.forEach(function (p, i) { var b = el('bdi', '', clock(p[0]) + ' – ' + clock(p[1])); if (i) td.appendChild(el('br')); td.appendChild(b); });
      }
      tr.appendChild(td); table.appendChild(tr);
    });
    wrap.appendChild(table);
    return wrap;
  }

  // م-١٣ — the clinic's template, colour, corners and movement. Scoped to
  // the boxes this script fills; "site" adds no dress, only the movement.
  var LOOK_CSS =
    '.pp-box{--pp-c:#0ea5e9;--pp-r:18px}.pp-r-medium{--pp-r:10px}.pp-r-square{--pp-r:3px}' +
    '.pp-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,230px),1fr));gap:14px}' +
    '.pp-t-soft .pp-card,.pp-t-soft .pp-review,.pp-t-soft .pp-photo{background:color-mix(in srgb,var(--pp-c) 8%,#fff);border-radius:var(--pp-r);padding:16px;box-shadow:0 6px 18px color-mix(in srgb,var(--pp-c) 14%,transparent);border:0;margin:0}' +
    '.pp-t-soft .pp-card h3{color:var(--pp-c);margin:0 0 6px}' +
    '.pp-t-formal .pp-card,.pp-t-formal .pp-review,.pp-t-formal .pp-photo{background:#fff;border:1px solid #e2e8f0;border-top:4px solid var(--pp-c);border-radius:var(--pp-r);padding:16px;margin:0}' +
    '.pp-t-formal .pp-card h3{margin:0 0 6px;letter-spacing:.2px}' +
    '.pp-t-playful .pp-card,.pp-t-playful .pp-review,.pp-t-playful .pp-photo{border:2px dashed color-mix(in srgb,var(--pp-c) 55%,#fff);border-radius:calc(var(--pp-r) + 6px);padding:16px;margin:0;transition:transform .25s}' +
    '.pp-t-playful .pp-card:nth-child(4n+1){background:#fff7ed}.pp-t-playful .pp-card:nth-child(4n+2){background:#f0fdf4}.pp-t-playful .pp-card:nth-child(4n+3){background:#eff6ff}.pp-t-playful .pp-card:nth-child(4n+4){background:#fdf2f8}' +
    '.pp-t-playful .pp-card:hover{transform:rotate(-1deg) scale(1.02)}.pp-t-playful .pp-card h3::before{content:"\\2605  ";color:var(--pp-c)}' +
    '.pp-box .pp-photo img{width:100%;aspect-ratio:4/3;object-fit:cover;border-radius:calc(var(--pp-r) - 4px);display:block}' +
    '.pp-box .pp-art-img{width:100%;aspect-ratio:16/9;object-fit:cover;display:block;margin:0 0 12px;border-radius:calc(var(--pp-r) - 4px)}' +
    '.pp-t-soft .pp-art-img,.pp-t-formal .pp-art-img,.pp-t-playful .pp-art-img{width:calc(100% + 32px);max-width:none;margin:-16px -16px 12px;border-radius:0}' +
    '.pp-box .pp-card.pp-art{overflow:hidden}.pp-box .pp-art h3{display:flex;align-items:center;gap:8px;flex-wrap:wrap}' +
    '.pp-new{font-size:.72em;font-weight:700;padding:2px 10px;border-radius:999px;background:#ef4444;color:#fff;animation:pp-glow 1.8s ease-in-out infinite}' +
    '@keyframes pp-glow{0%,100%{box-shadow:0 0 0 0 rgba(239,68,68,.45)}50%{box-shadow:0 0 0 7px rgba(239,68,68,0)}}' +
    '.pp-art-date{display:block;font-size:.85em;opacity:.7;margin:-2px 0 6px}' +
    '@media (prefers-reduced-motion:reduce){.pp-new{animation:none}}' +
    '.pp-credit{text-align:center;font-size:12px;line-height:1.7;opacity:.7;padding:14px 12px 22px}' +
    '.pp-box .pp-video{display:inline-block;margin-top:6px;padding:6px 14px;border-radius:999px;background:var(--pp-c);color:#fff;text-decoration:none}' +
    '.pp-box .pp-stars{color:#f59e0b;letter-spacing:2px}.pp-box .pp-review cite{opacity:.75;font-style:normal}' +
    '.pp-hours{display:grid;gap:8px}.pp-now{justify-self:start;padding:4px 12px;border-radius:999px;font-weight:700;font-size:.9em}' +
    '.pp-now-open{background:#dcfce7;color:#166534}.pp-now-closed{background:#fee2e2;color:#991b1b}' +
    '.pp-hours-table{border-collapse:collapse;width:100%;max-width:480px}.pp-hours-table th,.pp-hours-table td{padding:7px 10px;text-align:start;border-bottom:1px solid color-mix(in srgb,currentColor 12%,transparent)}' +
    '.pp-hours-table th{font-weight:600;white-space:nowrap}.pp-today{background:color-mix(in srgb,var(--pp-c) 12%,transparent);font-weight:700}.pp-today-tag{margin-inline-start:6px;font-size:.75em;color:var(--pp-c)}' +
    '@keyframes pp-fade{from{opacity:0}to{opacity:1}}@keyframes pp-slide{from{opacity:0;transform:translateY(18px)}to{opacity:1;transform:none}}' +
    '@keyframes pp-pop{0%{opacity:0;transform:scale(.88)}70%{opacity:1;transform:scale(1.03)}100%{opacity:1;transform:none}}' +
    '.pp-m-fade .pp-a,.pp-m-slide .pp-a,.pp-m-pop .pp-a{opacity:0}.pp-box .pp-a.pp-on{opacity:1;animation:var(--pp-anim) .55s ease-out both;animation-delay:var(--pp-d,0s)}' +
    '.pp-m-fade{--pp-anim:pp-fade}.pp-m-slide{--pp-anim:pp-slide}.pp-m-pop{--pp-anim:pp-pop}' +
    '@media (prefers-reduced-motion:reduce){.pp-a{opacity:1!important;animation:none!important}}' +
    // the season greeting
    '.pp-season{position:relative;overflow:hidden;display:flex;align-items:center;gap:14px;padding:16px 18px;border-radius:var(--pp-r,18px);color:#fff;margin:0 0 12px;animation:pp-slide .6s ease-out both;isolation:isolate}' +
    '.pp-season-top{border-radius:0;margin:0;justify-content:center}' +
    '.pp-season>*{position:relative;z-index:1}.pp-season>.pp-fx{z-index:0}' +
    '.pp-s-logo{width:58px;height:58px;border-radius:50%;object-fit:cover;background:#fff;border:3px solid #fff;box-shadow:0 4px 14px rgba(0,0,0,.28);flex:none}' +
    '.pp-s-ico{font-size:2em;line-height:1;flex:none;filter:drop-shadow(0 2px 4px rgba(0,0,0,.25));animation:pp-bob 2.4s ease-in-out infinite}' +
    '@keyframes pp-bob{0%,100%{transform:translateY(0) rotate(-3deg)}50%{transform:translateY(-6px) rotate(3deg)}}' +
    '.pp-s-words{min-width:0}.pp-s-t{font-weight:800;font-size:1.1em;line-height:1.5}.pp-s-sub{opacity:.92;font-size:.92em}' +
    '.pp-s-sig{margin-top:3px;font-size:.78em;font-weight:600;opacity:.8}' +
    '.pp-s-x{margin-inline-start:auto;background:rgba(255,255,255,.18);border:0;color:inherit;border-radius:999px;width:2em;height:2em;cursor:pointer;font:inherit;flex:none}' +
    '.pp-s-ramadan{background:linear-gradient(135deg,#1e1b4b,#4c1d95);color:#fde68a}.pp-s-eid_fitr,.pp-s-eid_adha{background:linear-gradient(135deg,#047857,#0d9488)}' +
    '.pp-s-christmas{background:linear-gradient(135deg,#7f1d1d,#166534)}.pp-s-newyear{background:linear-gradient(135deg,#0f172a,#1e3a8a)}.pp-s-winter{background:linear-gradient(135deg,#0369a1,#38bdf8)}' +
    '.pp-s-mothers{background:linear-gradient(135deg,#db2777,#f472b6)}.pp-s-back_to_school{background:linear-gradient(135deg,#ca8a04,#f59e0b)}.pp-s-other{background:linear-gradient(135deg,var(--pp-c,#0ea5e9),color-mix(in srgb,var(--pp-c,#0ea5e9) 60%,#000))}' +
    '.pp-fx{position:absolute;inset:0;pointer-events:none;overflow:hidden;transition:opacity 1.5s}.pp-fx-off{opacity:0}' +
    '.pp-fx i{position:absolute;top:-24px;font-style:normal;opacity:.9;will-change:transform}' +
    '@keyframes pp-fall{to{transform:translate3d(var(--dx,0),220px,0) rotate(200deg)}}' +
    '@keyframes pp-rise{from{transform:translate3d(0,40px,0);opacity:0}30%{opacity:.9}to{transform:translate3d(var(--dx,0),-160px,0);opacity:0}}' +
    '@keyframes pp-twinkle{0%,100%{opacity:.15;transform:scale(.6)}50%{opacity:1;transform:scale(1.15)}}' +
    '.pp-fx-snow i{color:#fff;animation:pp-fall linear infinite}' +
    '.pp-fx-hearts i{top:auto;bottom:-20px;color:#fff;animation:pp-rise ease-in infinite}' +
    '.pp-fx-stars i{color:#fcd34d;animation:pp-twinkle ease-in-out infinite}.pp-fx-sparkle i{color:#fff;animation:pp-twinkle ease-in-out infinite}' +
    '.pp-fx b{position:absolute;bottom:-60px;width:var(--w,24px);height:calc(var(--w,24px)*1.22);border-radius:50% 50% 48% 52%/58% 58% 42% 42%;background:radial-gradient(circle at 32% 28%,rgba(255,255,255,.75) 0 9%,transparent 10%),var(--c,#f43f5e);box-shadow:inset -4px -6px 0 rgba(0,0,0,.12);animation:pp-up linear infinite}' +
    '.pp-fx b::after{content:"";position:absolute;left:50%;top:100%;width:1px;height:26px;background:rgba(255,255,255,.55)}' +
    '@keyframes pp-up{0%{transform:translate3d(0,0,0)}50%{transform:translate3d(var(--dx,12px),-110px,0)}100%{transform:translate3d(0,-240px,0)}}' +
    '.pp-burst{z-index:2}.pp-burst u{position:absolute;left:50%;top:50%;width:7px;height:11px;background:var(--c);border-radius:2px;opacity:0;animation:pp-pop-c 1.3s cubic-bezier(.15,.7,.3,1) var(--d,0s) 1 forwards}' +
    '@keyframes pp-pop-c{0%{opacity:1;transform:translate(0,0) rotate(0)}100%{opacity:0;transform:translate(var(--x),var(--y)) rotate(var(--r))}}' +
    '@media (max-width:520px){.pp-season{gap:10px;padding:14px}.pp-s-logo{width:46px;height:46px}.pp-s-ico{font-size:1.6em}}' +
    '@media (prefers-reduced-motion:reduce){.pp-fx{display:none}.pp-season,.pp-s-ico{animation:none}}' +
    // م-١٧ — the free days and times in the booking form
    '.pp-free{--pp-c:#0ea5e9;display:grid;gap:8px;margin:4px 0}.pp-free-h{font-weight:700;font-size:.92em}' +
    '.pp-free-row{display:flex;gap:8px;overflow-x:auto;padding:2px 2px 6px;scrollbar-width:thin}.pp-free-times{flex-wrap:wrap;overflow:visible}' +
    '.pp-free .pp-free-row button{font:inherit;font-weight:500;cursor:pointer;border:1.5px solid color-mix(in srgb,var(--pp-c) 35%,#cbd5e1);background:#fff;color:#0f172a;border-radius:12px;padding:7px 12px;line-height:1.35;flex:none;width:auto;margin:0;box-shadow:none;transition:background .15s,border-color .15s}' +
    '.pp-free-day{display:flex;flex-direction:column;align-items:center;min-width:76px}.pp-free-day small{opacity:.75;font-size:.78em}' +
    '.pp-free .pp-free-row button[aria-pressed=true]{background:var(--pp-c);border-color:var(--pp-c);color:#fff}.pp-free .pp-free-row button:disabled{opacity:.45;cursor:not-allowed;text-decoration:line-through}' +
    '.pp-free-none{opacity:.8;font-size:.9em}';
  function css() {
    if (document.getElementById('pp-look-css')) return;
    var st = el('style'); st.id = 'pp-look-css'; st.textContent = LOOK_CSS; document.head.appendChild(st);
  }
  function dress(box, look) {
    look = look || {};
    var kind = box.getAttribute('data-pp');
    box.classList.add('pp-box', 'pp-t-' + (look.theme || 'site'), 'pp-m-' + (look.motion || 'fade'), 'pp-r-' + (look.corners || 'round'));
    if (/^#[0-9a-fA-F]{6}$/.test(look.colour || '')) box.style.setProperty('--pp-c', look.colour);
    if (look.theme && look.theme !== 'site' && ['services', 'articles', 'videos', 'photos', 'reviews'].indexOf(kind) >= 0) box.classList.add('pp-grid');
  }
  function animate(box, look) {
    if (!look || !look.motion || look.motion === 'none') return;
    var kids = Array.prototype.slice.call(box.children);
    kids.forEach(function (k, i) { k.classList.add('pp-a'); k.style.setProperty('--pp-d', Math.min(i * 0.08, 0.6) + 's'); });
    var done = false, io = null;
    var go = function () { if (done) return; done = true; if (io) io.disconnect(); kids.forEach(function (k) { k.classList.add('pp-on'); }); };
    // Never hidden for long: a page that is printed, read by a search engine
    // or never scrolled shows everything after a moment anyway.
    setTimeout(go, 2500);
    if (!('IntersectionObserver' in window)) return go();
    io = new IntersectionObserver(function (es) { if (es.some(function (e) { return e.isIntersecting; })) go(); }, { threshold: 0.05 });
    io.observe(box);
  }

  // م-١٤ — the season greeting, only between its dates, with its movement.
  var SEASON_ICON = { ramadan: '🌙', eid_fitr: '🎈', eid_adha: '🐑', christmas: '🎄', newyear: '✨', winter: '🎄', mothers: '💐', back_to_school: '🎒', other: '🎊' };
  function localDay() { var d = new Date(); return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0'); }
  function liveSeason(list) {
    var force = window.PP_PREVIEW_SEASON;
    if (typeof force === 'number' && list[force]) return list[force];
    var today = localDay();
    for (var i = 0; i < list.length; i++) {
      var x = list[i];
      if (x.on === false) continue;
      if ((x.from && x.from > today) || (x.to && x.to < today)) continue;
      return x;
    }
    return null;
  }
  // Like the vaccination program's parents' page: snow and stars drift,
  // balloons rise for the Eids with one burst of confetti, hearts float up —
  // and all of it fades by itself after 20 seconds, so it greets, not tires.
  var FX_COLOURS = ['#f43f5e', '#f59e0b', '#22c55e', '#3b82f6', '#a855f7', '#ec4899', '#14b8a6', '#facc15'];
  function rnd(a, b) { return a + Math.random() * (b - a); }
  function particles(fx) {
    var box = el('div', 'pp-fx pp-fx-' + fx), k, p;
    if (fx === 'confetti') {          // balloons
      for (k = 0; k < 9; k++) {
        p = el('b');
        p.style.left = rnd(4, 94).toFixed(1) + '%';
        p.style.setProperty('--c', FX_COLOURS[k % FX_COLOURS.length]);
        p.style.setProperty('--w', rnd(18, 30).toFixed(0) + 'px');
        p.style.setProperty('--dx', rnd(-20, 20).toFixed(0) + 'px');
        p.style.animationDuration = rnd(7, 12).toFixed(1) + 's';
        p.style.animationDelay = (-rnd(0, 7)).toFixed(1) + 's';
        box.appendChild(p);
      }
      return box;
    }
    var n = fx === 'snow' ? 18 : 14;
    for (k = 0; k < n; k++) {
      p = el('i', '', fx === 'snow' ? (k % 3 ? '❄' : '•') : fx === 'hearts' ? '♥' : fx === 'stars' ? (k % 4 ? '✦' : '✧') : '✧');
      p.style.left = rnd(0, 100).toFixed(1) + '%';
      if (fx === 'stars' || fx === 'sparkle') p.style.top = rnd(0, 85).toFixed(0) + '%';
      p.style.fontSize = rnd(8, 18).toFixed(0) + 'px';
      p.style.setProperty('--dx', rnd(-30, 30).toFixed(0) + 'px');
      p.style.animationDuration = (fx === 'stars' || fx === 'sparkle' ? rnd(2, 5) : rnd(5, 10)).toFixed(1) + 's';
      p.style.animationDelay = (-rnd(0, 6)).toFixed(1) + 's';
      box.appendChild(p);
    }
    return box;
  }
  function burst(card) {              // one pop of confetti from the greeting
    var cf = el('div', 'pp-fx pp-burst'), k, u, an, ds;
    for (k = 0; k < 36; k++) {
      u = el('u'); an = Math.random() * Math.PI * 2; ds = rnd(60, 190);
      u.style.setProperty('--c', FX_COLOURS[k % FX_COLOURS.length]);
      u.style.setProperty('--x', (Math.cos(an) * ds).toFixed(0) + 'px');
      u.style.setProperty('--y', (Math.sin(an) * ds * 0.6).toFixed(0) + 'px');
      u.style.setProperty('--r', rnd(-360, 360).toFixed(0) + 'deg');
      u.style.setProperty('--d', rnd(0.5, 0.8).toFixed(2) + 's');
      cf.appendChild(u);
    }
    card.appendChild(cf);
    setTimeout(function () { cf.remove(); }, 3000);
  }
  function season(site) {
    // A site that draws its own decorations (assets/occasions.js, its dates
    // from /occasions.js) shows them itself: a second greeting from here
    // would sit on top of it (م-٢٣).
    if (window.OCCASIONS) return;
    var x = liveSeason(site.seasons || []);
    var boxes = document.querySelectorAll('[data-pp="season"]');
    var old = document.querySelector('.pp-season-top'); if (old) old.remove();
    if (!x) return;
    var key = 'pp-season-' + x.kind + '-' + (x.from || '');
    try { if (!PREVIEW && window.localStorage && localStorage.getItem(key) === '1') return; } catch (e) { /* private mode */ }
    var words = (EN ? (x.en || x.ar) : (x.ar || x.en)) || '';
    var parts = words.split('|');
    var c = site.clinic || {}, name = pick(c, 'name');
    var logo = /^data:image\/(png|jpeg|webp|gif);base64,/.test(site.logo || '') && x.logo !== false ? site.logo : '';
    var quiet = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    var make = function (top) {
      var b = el('div', 'pp-season pp-s-' + x.kind + (top ? ' pp-season-top' : ''));
      b.setAttribute('role', 'status');
      var fx = (!quiet && x.fx && x.fx !== 'none') ? particles(x.fx) : null;
      if (fx) b.appendChild(fx);
      if (logo) { var im = el('img', 'pp-s-logo'); im.src = logo; im.alt = name; b.appendChild(im); }
      b.appendChild(el('span', 'pp-s-ico', SEASON_ICON[x.kind] || '🎊'));
      var t = el('div', 'pp-s-words'); t.appendChild(el('div', 'pp-s-t', parts[0].trim()));
      if (parts[1]) t.appendChild(el('div', 'pp-s-sub', parts.slice(1).join('|').trim()));
      if (name) t.appendChild(el('div', 'pp-s-sig', '— ' + name));
      b.appendChild(t);
      var cl = el('button', 'pp-s-x', '×'); cl.type = 'button'; cl.setAttribute('aria-label', T.hide);
      cl.addEventListener('click', function () { b.remove(); try { localStorage.setItem(key, '1'); } catch (e) { /* private mode */ } });
      b.appendChild(cl);
      if (fx) {
        if (x.fx === 'confetti') setTimeout(function () { burst(b); }, 700);
        setTimeout(function () { fx.classList.add('pp-fx-off'); setTimeout(function () { fx.remove(); }, 1600); }, 20000);
      }
      return b;
    };
    if (boxes.length) boxes.forEach(function (box) { box.textContent = ''; box.appendChild(make(false)); });
    else document.body.insertBefore(make(true), document.body.firstChild);
  }

  function fill(site) {
    css();
    document.querySelectorAll('[data-pp]').forEach(function (box) {
      var draw = DRAW[box.getAttribute('data-pp')];
      if (!draw) return;
      dress(box, site.look);
      if (box.getAttribute('data-pp') === 'season') return;
      box.textContent = '';
      draw(site).forEach(function (n) { box.appendChild(n); });
      animate(box, site.look);
    });
    season(site);
    credit();
  }

  // The program's credit and rights line, as at the foot of the program and
  // of the parents' page (the owner, 27 Dec 2026). In a page's own
  // <div data-pp-credit></div> when it has one, otherwise at the page's end.
  function credit() {
    if (document.querySelector('.pp-credit')) return;
    var box = el('div', 'pp-credit');
    box.setAttribute('dir', 'auto');
    box.appendChild(el('div', '', L.credit1));
    box.appendChild(el('div', '', L.credit2));
    var spot = document.querySelector('[data-pp-credit]');
    (spot || document.body).appendChild(box);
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
  // م-١٧ — with the clinic's «المواعيد الفاضية بس» on, the date box becomes
  // the free days, then the free times (booking by time) or the places left
  // (booking by turn); a full day shows, crossed out. Off, nothing changes.
  function dayLabel(d) {
    var x = new Date(d + 'T12:00:00');
    return [x.toLocaleDateString(EN ? 'en-GB' : 'ar-EG', { weekday: 'short' }),
            x.toLocaleDateString(EN ? 'en-GB' : 'ar-EG', { day: 'numeric', month: 'numeric' })];
  }
  function freePlaces(form, live) {
    var old = form.querySelector('.pp-free'); if (old) old.remove();
    var date = form.elements.wanted_date;
    if (!date || !live || live.off || !Array.isArray(live.days)) { if (date) { date.type = 'date'; date.hidden = false; } form._free = null; return; }
    css();
    var at = form.elements.wanted_time;
    if (!at) { at = el('input'); at.type = 'hidden'; at.name = 'wanted_time'; form.appendChild(at); }
    date.type = 'hidden'; date.value = ''; at.value = '';
    form._free = live;
    var box = el('div', 'pp-free'), days = el('div', 'pp-free-row'), times = el('div', 'pp-free-row pp-free-times');
    var colour = SITE && SITE.look && SITE.look.colour;
    if (/^#[0-9a-fA-F]{6}$/.test(colour || '')) box.style.setProperty('--pp-c', colour);
    box.appendChild(el('div', 'pp-free-h', L.pick_d)); box.appendChild(days);
    var tHead = el('div', 'pp-free-h', L.pick_t); tHead.hidden = true; box.appendChild(tHead); box.appendChild(times);
    var any = false;
    live.days.forEach(function (x) {
      var b = el('button', 'pp-free-day'), lab = dayLabel(x.d), full;
      b.type = 'button'; b.setAttribute('aria-pressed', 'false');
      b.appendChild(el('b', '', lab[0])); b.appendChild(el('span', '', lab[1]));
      if (live.mode === 'time') { full = !(x.slots && x.slots.length); }
      else { full = !(x.open || x.left > 0); b.appendChild(el('small', '', x.open ? L.open_day : full ? L.full : L.left + ' ' + x.left)); }
      if (full) { b.disabled = true; if (live.mode === 'time') b.appendChild(el('small', '', L.full)); }
      else any = true;
      b.addEventListener('click', function () {
        days.querySelectorAll('button').forEach(function (o) { o.setAttribute('aria-pressed', o === b ? 'true' : 'false'); });
        date.value = x.d; at.value = ''; times.textContent = '';
        tHead.hidden = live.mode !== 'time';
        if (live.mode !== 'time') return;
        x.slots.forEach(function (t) {
          var tb = el('button', '', clock(t)); tb.type = 'button'; tb.setAttribute('aria-pressed', 'false');
          tb.addEventListener('click', function () {
            times.querySelectorAll('button').forEach(function (o) { o.setAttribute('aria-pressed', o === tb ? 'true' : 'false'); });
            at.value = t;
          });
          times.appendChild(tb);
        });
      });
      days.appendChild(b);
    });
    if (!any) box.appendChild(el('p', 'pp-free-none', L.no_free));
    date.parentNode.insertBefore(box, date.nextSibling);
  }
  function loadFree(form) {
    return fetch(API + '/api/availability').then(function (r) { return r.ok ? r.json() : null; })
      .then(function (live) { freePlaces(form, live); }).catch(function () {});
  }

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
    loadFree(form);
    form.addEventListener('submit', function (e) {
      e.preventDefault();
      var data = {}, out = form.querySelector('[data-pp-result]') || form.appendChild(el('p', 'pp-result'));
      ['name', 'phone', 'wanted_date', 'wanted_time', 'message', 'website'].forEach(function (k) {
        var f = form.elements[k]; data[k] = f ? f.value : '';
      });
      if (form._free && !data.wanted_date) { out.textContent = L.must; return; }
      if (form._free && form._free.mode === 'time' && !data.wanted_time) { out.textContent = L.must_t; return; }
      data.lang = EN ? 'en' : 'ar';
      fetch(API + '/api/booking', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) })
        .then(function (r) {
          out.textContent = r.ok ? L.sent : (r.status === 429 ? L.later : r.status === 409 ? L.taken : L.failed);
          if (r.ok) { form.reset(); depositBox(form); }
          if (r.ok || r.status === 409) loadFree(form);
        })
        .catch(function () { out.textContent = L.failed; });
    });
  }

  if (PREVIEW) {
    // The preview sends nothing: «ابعت» shows what the family would see.
    SITE = PREVIEW;
    document.querySelectorAll('form[data-pp-booking]').forEach(function (form) {
      if (PREVIEW.availability) freePlaces(form, PREVIEW.availability);
      form.addEventListener('submit', function (e) {
        e.preventDefault();
        var out = form.querySelector('[data-pp-result]') || form.appendChild(el('p', 'pp-result'));
        out.textContent = L.sent; depositBox(form);
      });
    });
    fill(PREVIEW);
    return;
  }
  if (!API) return;
  document.querySelectorAll('form[data-pp-booking]').forEach(booking);
  fetch(API + '/api/site').then(function (r) { return r.ok ? r.json() : null; }).then(function (s) { if (s) { SITE = s; fill(s); } }).catch(function () {});
})();
