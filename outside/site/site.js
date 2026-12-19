// For any clinic's own website pages (WEBSITE_PLAN.md م-٦; the first is
// growellclinic.com): reads what the
// clinic published and fills the places marked for it. Put on a page:
//
//   <script src="/site.js" data-api="https://<the Worker's address>" defer></script>
//   <div data-pp="services"></div>   services | articles | videos | photos
//                                    | reviews | about | hours
//   <form data-pp-booking>…name, phone, wanted_date, message…</form>
//
// The language is the page's own (<html lang="en"> for English). Everything
// is put in as text: nothing the clinic typed is ever read as HTML.
(function () {
  'use strict';
  var me = document.currentScript;
  var API = ((me && me.getAttribute('data-api')) || '').replace(/\/+$/, '');
  var EN = (document.documentElement.lang || '').toLowerCase().indexOf('en') === 0;
  var L = EN ? { sent: 'Your request arrived — the clinic will call you.', failed: 'It did not go through. Please call the clinic.', later: 'Too many requests — please try again later.', watch: 'Watch' }
             : { sent: 'طلبك وصل — العيادة هتكلمك.', failed: 'الطلب ما وصلش. كلّم العيادة من فضلك.', later: 'طلبات كتير — جرّب كمان شوية.', watch: 'شوف الفيديو' };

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

  function booking(form) {
    form.addEventListener('submit', function (e) {
      e.preventDefault();
      var data = {}, out = form.querySelector('[data-pp-result]') || form.appendChild(el('p', 'pp-result'));
      ['name', 'phone', 'wanted_date', 'message', 'website'].forEach(function (k) {
        var f = form.elements[k]; data[k] = f ? f.value : '';
      });
      data.lang = EN ? 'en' : 'ar';
      fetch(API + '/api/booking', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) })
        .then(function (r) { out.textContent = r.ok ? L.sent : (r.status === 429 ? L.later : L.failed); if (r.ok) form.reset(); })
        .catch(function () { out.textContent = L.failed; });
    });
  }

  if (!API) return;
  document.querySelectorAll('form[data-pp-booking]').forEach(booking);
  fetch(API + '/api/site').then(function (r) { return r.ok ? r.json() : null; }).then(function (s) { if (s) fill(s); }).catch(function () {});
})();
