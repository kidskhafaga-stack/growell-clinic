// The clinic's WhatsApp relay (CONNECTHUB_PLAN.md §14): a Cloudflare Worker
// with one KV namespace (binding WA) and one secret (WA_RELAY_KEY).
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

// The page only opens Meta's own window and shows what Meta answers: the
// WhatsApp account's id and the number's id, to copy into the program. The
// one-time code Meta also hands back is not used — the clinic's permanent
// key is made by the owner himself in Business Settings, so no secret ever
// passes through here.
function connectPage(app, config) {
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
window.addEventListener('message', (event) => {
  if (!/(^|\.)facebook\.com$/.test(new URL(event.origin).hostname)) return;
  let data; try { data = JSON.parse(event.data); } catch (e) { return; }
  if (!data || data.type !== 'WA_EMBEDDED_SIGNUP') return;
  const d = data.data || {};
  if (data.event === 'FINISH' || data.event === 'FINISH_WHATSAPP_BUSINESS_APP_ONBOARDING') {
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
  FB.login(() => {}, { config_id: '${config}', response_type: 'code', override_default_response_type: true,
    extras: { setup: {}, featureType: 'whatsapp_business_app_onboarding', sessionInfoVersion: '3' } });
});
</script>
<script async defer crossorigin="anonymous" src="https://connect.facebook.net/en_US/sdk.js"></script>
</body></html>`;
}

export default {
  async fetch(req, env) {
    const url = new URL(req.url);
    const path = url.pathname.replace(/\/+$/, '') || '/';

    if (path === '/connect' && req.method === 'GET') {
      const app = url.searchParams.get('app') || '';
      const config = url.searchParams.get('config') || '';
      if (!/^\d{5,25}$/.test(app) || !/^\d{5,25}$/.test(config)) {
        return new Response('app= and config= (numbers from Meta) are needed', { status: 400 });
      }
      return new Response(connectPage(app, config), { headers: {
        'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-store',
        'Referrer-Policy': 'no-referrer', 'X-Frame-Options': 'DENY' } });
    }

    if (path === '/meta' && req.method === 'GET') {
      const cfg = JSON.parse((await env.WA.get('config')) || '{}');
      const word = url.searchParams.get('hub.verify_token') || '';
      if (url.searchParams.get('hub.mode') === 'subscribe' && cfg.verify_token && same(word, cfg.verify_token)) {
        return new Response(url.searchParams.get('hub.challenge') || '', { headers: { 'Content-Type': 'text/plain' } });
      }
      return new Response('', { status: 403 });
    }

    if (path === '/meta' && req.method === 'POST') {
      const sig = req.headers.get('X-Hub-Signature-256') || '';
      if (!/^sha256=[0-9a-f]{64}$/.test(sig)) return new Response('', { status: 403 });
      const body = await readBody(req);
      if (!body) return new Response('', { status: 413 });
      const waiting = await env.WA.list({ prefix: 'ev:', limit: MAX_WAITING });
      if (waiting.keys.length >= MAX_WAITING) return new Response('', { status: 503 });
      const id = newId();
      await env.WA.put('ev:' + id, JSON.stringify({ id, at: new Date().toISOString(), sig, body: b64(body) }),
        { expirationTtl: KEEP_DAYS * 86400 });
      return json({ ok: true });
    }

    if (path.startsWith('/api/')) {
      if (!authed(req, env)) return json({ ok: false }, 401);
      if (path === '/api/ping' && req.method === 'GET') {
        const waiting = await env.WA.list({ prefix: 'ev:', limit: MAX_WAITING });
        return json({ ok: true, version: VERSION, waiting: waiting.keys.length });
      }
      if (path === '/api/events' && req.method === 'GET') {
        const listed = await env.WA.list({ prefix: 'ev:', limit: PAGE });
        const events = [];
        for (const k of listed.keys) {
          const v = await env.WA.get(k.name);
          if (v) events.push(JSON.parse(v));
        }
        events.sort((a, b) => (a.id < b.id ? -1 : 1));
        return json({ ok: true, events, more: !listed.list_complete });
      }
      if (path === '/api/events/done' && req.method === 'POST') {
        let got = null;
        try { got = await req.json(); } catch (e) { got = null; }
        const ids = got && Array.isArray(got.ids) ? got.ids.slice(0, 1000) : [];
        for (const id of ids) if (/^[0-9a-z]{10}[0-9a-f]{12}$/.test(id)) await env.WA.delete('ev:' + id);
        return json({ ok: true });
      }
      if (path === '/api/config' && req.method === 'PUT') {
        let got = null;
        try { got = await req.json(); } catch (e) { got = null; }
        const word = got && typeof got.verify_token === 'string' ? got.verify_token.trim().slice(0, 200) : '';
        await env.WA.put('config', JSON.stringify({ verify_token: word }));
        return json({ ok: true });
      }
      return json({ ok: false }, 404);
    }

    return new Response('', { status: 404 });
  },
};
