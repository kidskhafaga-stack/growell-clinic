// The clinic's WhatsApp relay (CONNECTHUB_PLAN.md §14): a Cloudflare Worker
// with one Durable Object (binding RELAY, class Relay) and one secret
// (WA_RELAY_KEY).
//
// The queue is the Durable Object's own SQLite, not KV: Cloudflare's free
// plan gives a whole account 1,000 KV «list» calls and 1,000 KV writes a day,
// which the clinic's other Workers already use up, and every WhatsApp message
// brings three or four deliveries (sent, delivered, read …). A SQLite Durable
// Object is on the free plan too, with 100,000 row writes a day, it is part
// of this Worker (nothing else to create or bind), and a waiting delivery is
// one row.
//
// The program lives inside the clinic, where Meta cannot reach it. Meta
// sends here instead; this keeps each delivery exactly as it arrived — the
// raw bytes and Meta's signature — until the program collects it. The
// program checks the signature itself, with the App Secret in its own
// settings, so a delivery nobody signed is thrown away there, and the
// WhatsApp key and the App Secret never come here.
//
//   GET  /meta               → Meta's handshake (hub.challenge), with the
//                              verify token the program sent (public)
//   POST /meta               → a delivery from Meta: kept, untouched (public)
//   GET  /api/events         → the program collects what waits (key)
//   POST /api/events/done    → {ids}: kept there, so deleted here (key)
//   PUT  /api/config         → {verify_token}: the program's handshake word (key)
//   GET  /api/ping           → alive, and how many wait (key)
//   GET  /connect?app=&config= → «اربط رقم العيادة»: Meta's Embedded Signup
//                              for a number already on the WhatsApp Business
//                              app (public; the two ids are not secrets)
//
// When the program is off, deliveries wait here (seven days) and arrive as
// soon as it opens. Past MAX_WAITING it answers 503, so Meta tries again
// later rather than a delivery being lost.
const VERSION = 'wa-1';
const MAX_BODY = 512 * 1024;
const MAX_WAITING = 1000;
const KEEP_DAYS = 7;
const PAGE = 200;

// Only Meta's own networks send real deliveries (Facebook's AS32934, AS63293
// and AS54115). Anything from elsewhere may be forged: it waits in a small
// lane of its own (MAX_OTHER, OTHER_PER_MINUTE from one address), so a flood
// of fake deliveries can never fill the queue Meta's real ones use. The
// program still checks every signature itself, in both lanes.
const META_ASNS = new Set([32934, 63293, 54115]);
const MAX_OTHER = 50;
const OTHER_PER_MINUTE = 10;
const otherSeen = new Map();
function laneOf(req) {
  const asn = Number(req.cf && req.cf.asn);
  return META_ASNS.has(asn) ? 'meta' : 'other';
}
function tooFast(ip) {
  const minute = Math.floor(Date.now() / 60000);
  const key = ip + ' ' + minute;
  const n = (otherSeen.get(key) || 0) + 1;
  otherSeen.set(key, n);
  if (otherSeen.size > 5000) for (const k of otherSeen.keys()) if (!k.endsWith(' ' + minute)) otherSeen.delete(k);
  return n > OTHER_PER_MINUTE;
}

// The tables are made on first use, so a new clinic has nothing to run by
// hand. `env.DB` is the few D1-style calls below, over the Durable Object's
// SQLite (sqlDb) — or, in the test, over node:sqlite.
let ready = null;
function db(env) {
  if (!ready) {
    ready = env.DB.batch([
      env.DB.prepare('CREATE TABLE IF NOT EXISTS events (id TEXT PRIMARY KEY, at TEXT NOT NULL, sig TEXT NOT NULL, body TEXT NOT NULL)'),
      env.DB.prepare('CREATE TABLE IF NOT EXISTS config (k TEXT PRIMARY KEY, v TEXT NOT NULL)'),
    ]).then(() => env.DB.prepare("ALTER TABLE events ADD COLUMN lane TEXT NOT NULL DEFAULT 'meta'").run()
      .catch(() => { /* the column is there already */ }))
      .catch((e) => { ready = null; throw e; });
  }
  return ready.then(() => env.DB);
}

async function waitingCount(d, lane) {
  const row = lane
    ? await d.prepare('SELECT COUNT(*) AS n FROM events WHERE lane = ?').bind(lane).first()
    : await d.prepare('SELECT COUNT(*) AS n FROM events').first();
  return row ? Number(row.n) : 0;
}

// The handshake words Meta may ask for: WhatsApp's, and the Page app's
// (Messenger and Instagram) when the clinic uses that one too.
async function verifyWords(d) {
  const row = await d.prepare("SELECT v FROM config WHERE k = 'verify_tokens'").first();
  if (row) { try { const l = JSON.parse(row.v); if (Array.isArray(l)) return l.map(String); } catch (e) { /* below */ } }
  const one = await d.prepare("SELECT v FROM config WHERE k = 'verify_token'").first();
  return one && one.v ? [String(one.v)] : [];
}

function json(body, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: {
    'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' } });
}

function same(a, b) {
  // Length first, then every character, so the time taken does not say
  // how much of a guess was right.
  if (typeof a !== 'string' || typeof b !== 'string' || a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}

function authed(req, env) {
  const key = env.WA_RELAY_KEY || '';
  const got = (req.headers.get('Authorization') || '').replace(/^Bearer\s+/i, '');
  return key.length >= 24 && same(got, key);
}

function b64(bytes) {
  let s = '';
  const u = new Uint8Array(bytes);
  for (let i = 0; i < u.length; i += 0x8000) s += String.fromCharCode.apply(null, u.subarray(i, i + 0x8000));
  return btoa(s);
}

let seq = 0;
function newId() {
  // Time first, then a counter, so the program collects them in the order
  // they came even within one millisecond; then a little chance.
  const r = new Uint8Array(4); crypto.getRandomValues(r);
  seq = (seq + 1) & 0xffff;
  return Date.now().toString(36).padStart(10, '0') + seq.toString(16).padStart(4, '0') +
    [...r].map((x) => x.toString(16).padStart(2, '0')).join('');
}

async function readBody(req) {
  const len = parseInt(req.headers.get('Content-Length') || '0', 10);
  if (len > MAX_BODY) return null;
  const buf = await req.arrayBuffer();
  return buf.byteLength > MAX_BODY ? null : buf;
}

// The page opens Meta's own window (a QR code the clinic's phone scans) and
// hands what Meta answers back to the program window that opened it — the
// WhatsApp account's id, the number's id and Meta's one-time code — so the
// program finishes on its own (CONNECTHUB_PLAN.md §13). The code is worth
// nothing without the app's secret, which only the program holds: it is
// traded there, never here. ``back`` is that window's origin; the answer is
// posted to it alone. Opened on its own (no ``back``), the page shows the two
// ids to copy as before.
function connectPage(app, config, back) {
  return `<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>اربط رقم العيادة — WhatsApp</title>
<style>
body{font-family:system-ui,"Segoe UI",Tahoma,sans-serif;background:#f4f7f5;color:#1d2b24;margin:0;padding:24px}
.box{max-width:560px;margin:0 auto;background:#fff;border-radius:16px;padding:24px;box-shadow:0 2px 14px rgba(0,0,0,.07)}
h1{font-size:1.25rem;margin:0 0 8px}p,li{line-height:1.8}
button{background:#1f8f5f;color:#fff;border:0;border-radius:10px;padding:12px 22px;font-size:1rem;cursor:pointer}
button:disabled{opacity:.5}.out{margin-top:18px;padding:14px;border-radius:10px;background:#eef6f1;display:none}
code{direction:ltr;display:inline-block;background:#fff;padding:2px 8px;border-radius:6px;user-select:all}
.bad{background:#fdeeee}
</style></head><body><div class="box">
<h1>اربط رقم العيادة بالبرنامج</h1>
<p>الرقم بيفضل شغال على تطبيق WhatsApp Business على موبايل العيادة، وكمان البرنامج يبعت ويستقبل عليه.</p>
<ol>
<li>خلي موبايل العيادة جنبك، والتطبيق محدّث (2.24.17 أو أحدث).</li>
<li>دوس «اربط»، وادخل بحساب فيسبوك اللي عنده البيزنس، واختار «ربط تطبيق WhatsApp Business» ورقم العيادة.</li>
<li>هيظهر على الموبايل طلب ربط — وافق عليه، ووافق على نقل المحادثات لو حابب.</li>
</ol>
<button id="go" disabled>اربط</button>
<div class="out" id="out"></div>
<p style="font-size:.85rem;color:#5b6b63;margin-top:18px">بعد الربط عندك ٢٤ ساعة تدوس في البرنامج «اسحب جهات الاتصال والمحادثات القديمة» — Meta بتسمح بيها مرة واحدة بس.</p>
</div>
<script>
const out = document.getElementById('out');
function show(html, bad){ out.style.display='block'; out.className='out'+(bad?' bad':''); out.innerHTML=html; }
function esc(s){ return String(s==null?'':s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])); }
const BACK = ${JSON.stringify(back || '')};
const got = { code: '', waba_id: '', phone_number_id: '' };
function handBack() {
  if (!BACK || !window.opener || !got.code || !got.waba_id) return false;
  window.opener.postMessage({ type: 'pp-wa-linked', code: got.code, waba_id: got.waba_id,
    phone_number_id: got.phone_number_id }, BACK);
  show('✅ اتربط — البرنامج بيكمّل الباقي لوحده، ارجع له.');
  setTimeout(() => window.close(), 2500);
  return true;
}
window.addEventListener('message', (event) => {
  if (!/(^|\.)facebook\.com$/.test(new URL(event.origin).hostname)) return;
  let data; try { data = JSON.parse(event.data); } catch (e) { return; }
  if (!data || data.type !== 'WA_EMBEDDED_SIGNUP') return;
  const d = data.data || {};
  if (data.event === 'FINISH' || data.event === 'FINISH_WHATSAPP_BUSINESS_APP_ONBOARDING') {
    got.waba_id = String(d.waba_id || ''); got.phone_number_id = String(d.phone_number_id || '');
    if (handBack()) return;
    show('✅ اتربط. اكتب في البرنامج (الرسايل ← الربط ← Cloud API):<br>' +
      'رقم حساب الواتساب (WABA ID): <code>' + esc(d.waba_id) + '</code><br>' +
      (d.phone_number_id ? 'Phone Number ID: <code>' + esc(d.phone_number_id) + '</code>' :
        'Phone Number ID: من WhatsApp Manager ← Phone numbers'));
  } else if (data.event === 'CANCEL') {
    show('الربط اتقفل قبل ما يخلص' + (d.current_step ? ' (عند: ' + esc(d.current_step) + ')' : '') + '. جرّب تاني.', true);
  } else if (data.event === 'ERROR') {
    show('Meta رجّعت خطأ: ' + esc(d.error_message) + ' (' + esc(d.error_code) + ')', true);
  }
});
window.fbAsyncInit = function () {
  FB.init({ appId: '${app}', autoLogAppEvents: true, xfbml: false, version: 'v21.0' });
  document.getElementById('go').disabled = false;
};
document.getElementById('go').addEventListener('click', () => {
  FB.login((res) => { got.code = (res && res.authResponse && res.authResponse.code) || ''; handBack(); }, { config_id: '${config}', response_type: 'code', override_default_response_type: true,
    extras: { setup: {}, featureType: 'whatsapp_business_app_onboarding', sessionInfoVersion: '3' } });
});
</script>
<script async defer crossorigin="anonymous" src="https://connect.facebook.net/en_US/sdk.js"></script>
</body></html>`;
}

function sqlDb(sql) {
  const stmt = (q, args = []) => ({
    bind: (...a) => stmt(q, a),
    async run() { sql.exec(q, ...args); return { success: true }; },
    async all() { return { results: sql.exec(q, ...args).toArray() }; },
    async first() { return sql.exec(q, ...args).toArray()[0] || null; },
  });
  return {
    prepare: (q) => stmt(q),
    async batch(list) { const out = []; for (const x of list) out.push(await x.run()); return out; },
  };
}

// One instance holds the whole queue, so counting and ordering are exact.
export class Relay {
  constructor(ctx, env) { this.env = { ...env, DB: sqlDb(ctx.storage.sql) }; }
  fetch(req) { return handle(req, this.env); }
}

export default {
  async fetch(req, env) {
    const path = new URL(req.url).pathname.replace(/\/+$/, '') || '/';
    if (path === '/meta' && req.method === 'POST') {
      // Written here, over anything the sender put, so the queue can trust them.
      const h = new Headers(req.headers);
      h.set('X-Relay-Lane', laneOf(req));
      h.set('X-Relay-IP', req.headers.get('CF-Connecting-IP') || 'unknown');
      req = new Request(req, { headers: h });
    }
    if (!env.DB && env.RELAY && (path === '/meta' || path.startsWith('/api/'))) {
      return env.RELAY.get(env.RELAY.idFromName('clinic')).fetch(req);
    }
    return handle(req, env);
  },
};

async function handle(req, env) {
  {
    const url = new URL(req.url);
    const path = url.pathname.replace(/\/+$/, '') || '/';

    if (path === '/connect' && req.method === 'GET') {
      const app = url.searchParams.get('app') || '';
      const config = url.searchParams.get('config') || '';
      if (!/^\d{5,25}$/.test(app) || !/^\d{5,25}$/.test(config)) {
        return new Response('app= and config= (numbers from Meta) are needed', { status: 400 });
      }
      // Only a plain origin (scheme, host, port) — the clinic's own program.
      let back = url.searchParams.get('back') || '';
      if (back && !/^https?:\/\/[A-Za-z0-9.-]+(:\d{1,5})?$/.test(back)) {
        return new Response('back= is an origin only', { status: 400 });
      }
      return new Response(connectPage(app, config, back), { headers: {
        'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-store',
        'Referrer-Policy': 'no-referrer', 'X-Frame-Options': 'DENY' } });
    }

    if (path === '/meta' && req.method === 'GET') {
      const saved = await verifyWords(await db(env));
      const word = url.searchParams.get('hub.verify_token') || '';
      let match = false;
      for (const w of saved) if (w && same(word, w)) match = true;
      if (url.searchParams.get('hub.mode') === 'subscribe' && match) {
        return new Response(url.searchParams.get('hub.challenge') || '', { headers: { 'Content-Type': 'text/plain' } });
      }
      return new Response('', { status: 403 });
    }

    if (path === '/meta' && req.method === 'POST') {
      const sig = req.headers.get('X-Hub-Signature-256') || '';
      if (!/^sha256=[0-9a-f]{64}$/.test(sig)) return new Response('', { status: 403 });
      const body = await readBody(req);
      if (!body) return new Response('', { status: 413 });
      const lane = req.headers.get('X-Relay-Lane') === 'meta' ? 'meta' : 'other';
      if (lane === 'other' && tooFast(req.headers.get('X-Relay-IP') || 'unknown')) return new Response('', { status: 429 });
      const d = await db(env);
      if ((await waitingCount(d, lane)) >= (lane === 'meta' ? MAX_WAITING : MAX_OTHER)) return new Response('', { status: 503 });
      await d.prepare('INSERT INTO events (id, at, sig, body, lane) VALUES (?, ?, ?, ?, ?)')
        .bind(newId(), new Date().toISOString(), sig, b64(body), lane).run();
      return json({ ok: true });
    }

    if (path.startsWith('/api/')) {
      if (!authed(req, env)) return json({ ok: false }, 401);
      const d = await db(env);
      if (path === '/api/ping' && req.method === 'GET') {
        return json({ ok: true, version: VERSION, waiting: await waitingCount(d) });
      }
      if (path === '/api/events' && req.method === 'GET') {
        // Kept seven days: older ones (the program off for a week) are gone.
        const old = new Date(Date.now() - KEEP_DAYS * 86400000).toISOString();
        await d.prepare('DELETE FROM events WHERE at < ?').bind(old).run();
        const got = await d.prepare('SELECT id, at, sig, body FROM events ORDER BY id LIMIT ?').bind(PAGE + 1).all();
        const rows = got.results || [];
        return json({ ok: true, events: rows.slice(0, PAGE), more: rows.length > PAGE });
      }
      if (path === '/api/events/done' && req.method === 'POST') {
        let got = null;
        try { got = await req.json(); } catch (e) { got = null; }
        const ids = got && Array.isArray(got.ids) ? got.ids.slice(0, 1000) : [];
        const good = ids.filter((id) => typeof id === 'string' && /^[0-9a-z]{10}[0-9a-f]{12}$/.test(id));
        const del = d.prepare('DELETE FROM events WHERE id = ?');
        for (let i = 0; i < good.length; i += 100) await d.batch(good.slice(i, i + 100).map((id) => del.bind(id)));
        return json({ ok: true });
      }
      if (path === '/api/config' && req.method === 'PUT') {
        let got = null;
        try { got = await req.json(); } catch (e) { got = null; }
        let words = got && Array.isArray(got.verify_tokens) ? got.verify_tokens : [got && got.verify_token];
        words = words.filter((w) => typeof w === 'string' && w.trim()).map((w) => w.trim().slice(0, 200)).slice(0, 5);
        await d.prepare("INSERT INTO config (k, v) VALUES ('verify_tokens', ?) ON CONFLICT(k) DO UPDATE SET v = excluded.v")
          .bind(JSON.stringify(words)).run();
        return json({ ok: true });
      }
      return json({ ok: false }, 404);
    }

    return new Response('', { status: 404 });
  }
}
