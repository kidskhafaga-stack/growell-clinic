
const ID_RE = /^[A-Za-z0-9_-]{8,40}$/
const MAX_TRIES = 5          // محاولات تاريخ ميلاد غلط
const LOCK_SECONDS = 900     // قفل ربع ساعة بعدها

const SEC_HEADERS = {
  'Cache-Control': 'no-store',
  'X-Robots-Tag': 'noindex, nofollow',
  'Referrer-Policy': 'no-referrer',
  'X-Content-Type-Options': 'nosniff',
}

function json(obj, status = 200) {
  return new Response(JSON.stringify(obj), { status, headers: { 'Content-Type': 'application/json; charset=utf-8', ...SEC_HEADERS } })
}
function html(body, status = 200) {
  return new Response(body, { status, headers: { 'Content-Type': 'text/html; charset=utf-8', ...SEC_HEADERS } })
}
function authed(req, env) {
  const h = req.headers.get('Authorization') || ''
  const t = env.UPLOAD_TOKEN || ''
  if (!t || h.length !== ('Bearer ' + t).length) return false
  let diff = 0; const a = h, b = 'Bearer ' + t
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i)
  return diff === 0
}

export default {
  async fetch(req, env) {
    const url = new URL(req.url)
    const p = url.pathname
    let m

    // ── من البرنامج (بمفتاح الرفع) ──
    if (p === '/api/ping') {
      if (!authed(req, env)) return json({ error: 'unauthorized' }, 401)
      return json({ ok: true, msg: 'pong', kv: !!env.CERTS })
    }
    if (p === '/api/reqs' && req.method === 'GET') { if (!authed(req, env)) return json({ error: 'unauthorized' }, 401); const out = []; let cursor; for (let i = 0; i < 5; i++) { const l = await env.CERTS.list({ prefix: 'q:', cursor }); for (const k of l.keys) { const v = await env.CERTS.get(k.name); if (v) out.push({ key: k.name, ...JSON.parse(v) }) } if (l.list_complete) break; cursor = l.cursor } return json({ ok: true, reqs: out }) } if (p === '/api/reqs' && req.method === 'DELETE') { if (!authed(req, env)) return json({ error: 'unauthorized' }, 401); const b = await req.json().catch(() => ({})); const k = String((b && b.key) || ''); if (!/^q:[pf]:[A-Za-z0-9_-]+:[0-9]+:[A-Za-z0-9_-]*$/.test(k)) return json({ error: 'bad key' }, 400); await env.CERTS.delete(k); return json({ ok: true }) } if (p === '/api/stats' && req.method === 'GET') {
      if (!authed(req, env)) return json({ error: 'unauthorized' }, 401)
      const out = {}; let cursor
      for (let i = 0; i < 10; i++) {
        const l = await env.CERTS.list({ prefix: 's:', cursor })
        for (const k of l.keys) { const v = await env.CERTS.get(k.name); if (v) out[k.name.slice(2)] = JSON.parse(v) }
        if (l.list_complete) break; cursor = l.cursor
      }
      return json({ ok: true, stats: out })
    }
    if ((m = p.match(/^\/api\/(c|p|f)\/([^/]+)$/))) {
      const K = m[1], id = m[2]; if (!ID_RE.test(id)) return json({ error: 'bad id' }, 400)
      if (req.method === 'PUT') {
        if (!authed(req, env)) return json({ error: 'unauthorized' }, 401)
        const b = await req.json().catch(() => null)
        if (!b || !b.ct || !b.nonce || !b.tag || !b.check || !b.exp) return json({ error: 'bad body' }, 400)
        const now = Math.floor(Date.now() / 1000)
        if (b.exp < now + 120) return json({ error: 'expired' }, 400)
        await env.CERTS.put(K + ':' + id, JSON.stringify({ ct: b.ct, nonce: b.nonce, tag: b.tag, check: b.check, exp: b.exp, cert: String(b.cert || ''), ph: b.ph ? 1 : 0, code: b.code ? 1 : 0, hint: String(b.hint || '').replace(/[^0-9]/g, '').slice(0, 3), wraps: (Array.isArray(b.wraps) ? b.wraps.filter(w => w && /^[0-9a-f]{64}$/.test(w.check) && /^[0-9a-f]{64}$/.test(w.w)).slice(0, 16).map(w => ({ check: w.check, w: w.w })) : []) }), { expiration: b.exp })
        await env.CERTS.delete('f:' + K + id)
        return json({ ok: true })
      }
      if (req.method === 'DELETE') {
        if (!authed(req, env)) return json({ error: 'unauthorized' }, 401)
        await env.CERTS.delete(K + ':' + id)
        return json({ ok: true })
      }
    }

    if (p === '/api/brand') {
      if (req.method === 'PUT') {
        if (!authed(req, env)) return json({ error: 'unauthorized' }, 401)
        const b = await req.json().catch(() => null)
        if (!b) return json({ error: 'bad body' }, 400)
        await env.CERTS.put('brand', JSON.stringify(b))
        return json({ ok: true })
      }
      return new Response(await env.CERTS.get('brand') || '{}', { headers: { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'public, max-age=300' } })
    }

    // ── من موبايل ولي الأمر ──
    if (p === '/icon.png') {
      const b = JSON.parse(await env.CERTS.get('brand') || '{}')
      const u = String(b.logo_unit || b.logo_center || '')
      const mm = u.match(/^data:([^;]+);base64,(.+)$/)
      if (!mm) return new Response('', { status: 404 })
      const bin = Uint8Array.from(atob(mm[2]), c => c.charCodeAt(0))
      return new Response(bin, { headers: { 'Content-Type': mm[1], 'Cache-Control': 'public, max-age=86400' } })
    }
    if ((m = p.match(/^\/api\/(c|p|f)\/([^/]+)\/meta$/))) {
      if (!ID_RE.test(m[2])) return json({ error: 'bad id' }, 400)
      const raw = await env.CERTS.get(m[1] + ':' + m[2])
      if (!raw) return json({ error: 'gone' }, 404)
      const mr = JSON.parse(raw); return json({ ph: mr.ph ? 1 : 0, code: mr.code ? 1 : 0, hint: mr.hint || '' })
    }
    if ((m = p.match(/^\/api\/(c|p|f)\/([^/]+)\/open$/)) && req.method === 'POST') {
      const K = m[1], id = m[2]; if (!ID_RE.test(id)) return json({ error: 'bad id' }, 400)
      const fk = 'f:' + K + id
      const fails = parseInt(await env.CERTS.get(fk) || '0', 10)
      if (fails >= MAX_TRIES) return json({ error: 'locked', minutes: Math.ceil(LOCK_SECONDS / 60) }, 429)
      const raw = await env.CERTS.get(K + ':' + id)
      if (!raw) return json({ error: 'gone' }, 404)
      const rec = JSON.parse(raw)
      const b = await req.json().catch(() => ({}))
      const wr = (b && typeof b.check === 'string' && Array.isArray(rec.wraps)) ? rec.wraps.find(w => w.check === b.check) : null; if (!b || typeof b.check !== 'string' || (b.check !== rec.check && !wr)) {
        await env.CERTS.put(fk, String(fails + 1), { expirationTtl: LOCK_SECONDS })
        await stat(env, K, id, req, b, rec.exp, false)
        return json({ error: 'wrong', left: Math.max(0, MAX_TRIES - fails - 1) }, 401)
      }
      await env.CERTS.delete(fk)
      if (!b.again) await stat(env, K, id, req, b, rec.exp, true)
      return json({ ct: rec.ct, nonce: rec.nonce, tag: rec.tag, cert: rec.cert, exp: rec.exp, w: wr ? wr.w : (rec.wraps && rec.wraps.length ? (rec.wraps.find(x => x.check === rec.check) || {}).w : undefined) })
    }
    if ((m = p.match(/^\/api\/(p|f)\/([^/]+)\/req$/)) && req.method === 'POST') { const K = m[1], id = m[2]; if (!ID_RE.test(id)) return json({ error: 'bad id' }, 400); const raw = await env.CERTS.get(K + ':' + id); if (!raw) return json({ error: 'gone' }, 404); const rec = JSON.parse(raw); const b = await req.json().catch(() => ({})); const ok = b && typeof b.check === 'string' && (b.check === rec.check || (Array.isArray(rec.wraps) && rec.wraps.some(w => w.check === b.check))); if (!ok) return json({ error: 'wrong' }, 401); const ref = String(b.ref || '').replace(/[^A-Za-z0-9_-]/g, '').slice(0, 24); const pre = 'q:' + K + ':' + id + ':'; const l = await env.CERTS.list({ prefix: pre }); if (l.keys.some(k => k.name.endsWith(':' + ref))) return json({ ok: true, dup: 1 }); if (l.keys.length >= 6) return json({ error: 'many' }, 429); const ts = Date.now(); await env.CERTS.put(pre + ts + ':' + ref, JSON.stringify({ k: K, id, ref, at: new Date(ts).toISOString(), lang: b.lang === 'en' ? 'en' : 'ar' }), { expirationTtl: 86400 * 30 }); return json({ ok: true }) } if ((m = p.match(/^\/(?:c|p|f)\/([^/]+)$/)) && req.method === 'GET') {
      if (!ID_RE.test(m[1])) return html(PAGE_MSG('اللينك مش صحيح'), 404)
      return html(VIEWER)
    }
    if (p === '/' || p === '') return html(VIEWER)
    return html(PAGE_MSG('الصفحة مش موجودة'), 404)
  }
}

// إحصائيات الفتح: العدد والتاريخ والبلد/المدينة التقريبية (من Cloudflare) ونوع الجهاز واللغة — من غير IP
async function stat(env, K, id, req, b, exp, ok) {
  try {
    const sk = 's:' + K + ':' + id
    const s = JSON.parse(await env.CERTS.get(sk) || '{}')
    const now = new Date().toISOString().slice(0, 16).replace('T', ' ')
    if (ok) {
      const cf = req.cf || {}
      const inc = (f, k) => { if (!k) return; s[f] = s[f] || {}; s[f][k] = (s[f][k] || 0) + 1 }
      s.n = (s.n || 0) + 1; s.first = s.first || now; s.last = now
      inc('cc', cf.country || '?'); inc('ci', cf.city ? (cf.city + (cf.country ? ', ' + cf.country : '')) : '')
      const ua = req.headers.get('User-Agent') || ''
      inc('dv', /iPhone|iPad|iPod/i.test(ua) ? 'iPhone' : /Android/i.test(ua) ? 'Android' : /Mobile/i.test(ua) ? 'mobile' : 'computer')
      inc('lg', b && (b.lang === 'en' || b.lang === 'ar') ? b.lang : '')
    } else { s.bad = (s.bad || 0) + 1 }
    const ttl = Math.max(Math.floor(Date.now() / 1000) + 86400 * 30, (exp || 0) + 86400 * 400)
    await env.CERTS.put(sk, JSON.stringify(s), { expiration: ttl })
  } catch (e) {}
}

const PAGE_MSG = t => `<!DOCTYPE html><html lang="ar" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>APC</title><style>body{font-family:system-ui,Tahoma,sans-serif;background:#f1f5f9;display:flex;min-height:100vh;align-items:center;justify-content:center;margin:0}
div{background:#fff;padding:28px 30px;border-radius:16px;box-shadow:0 6px 24px rgba(0,0,0,.08);font-size:18px;font-weight:700;color:#022d3b;text-align:center;line-height:1.8;max-width:420px}</style></head>
<body><div>${t}</div></body></html>`

const VIEWER = `<!DOCTYPE html><html lang="ar" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="theme-color" content="#022d3b">
<meta name="apple-mobile-web-app-title" content="تطعيمات APC">
<link rel="apple-touch-icon" href="/icon.png">
<link rel="icon" href="/icon.png">
<title>شهادة التطعيمات | مركز الإسكندرية لطب الأطفال</title>
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Cairo:wght@400;600;700;900&display=swap" rel="stylesheet">
<script src="https://cdnjs.cloudflare.com/ajax/libs/js-sha3/0.9.3/sha3.min.js"></script>
<style>
:root{--ink:#022d3b;--teal:#0a5e78;--cy:#00b4d8;--muted:#64748b;--line:#e0f2fe;--bg:#f3f7f9}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;font-family:'Cairo',system-ui,sans-serif;background:var(--bg);color:var(--ink)}
.hero{background:linear-gradient(150deg,#022d3b 0%,#0a5e78 55%,#0e7490 100%);color:#fff;padding:20px 16px 70px;text-align:center;position:relative;overflow:hidden}
.hero:after{content:"";position:absolute;inset:auto -10% -40px -10%;height:80px;background:var(--bg);border-radius:50% 50% 0 0}
.hero:before{content:"";position:absolute;width:340px;height:340px;left:50%;top:-60px;transform:translateX(-50%);background:radial-gradient(closest-side,rgba(165,228,245,.22),transparent 70%);pointer-events:none}
.kids{position:relative;display:block;width:min(56vw,230px);height:auto;margin:8px auto 0;filter:drop-shadow(0 6px 14px rgba(0,0,0,.28));transform-origin:50% 100%}
.kids.ph{aspect-ratio:640/400}
.ul{position:absolute;top:14px;inset-inline-start:14px;width:54px;height:54px;border-radius:50%;background:#fff;box-shadow:0 3px 10px rgba(0,0,0,.25);z-index:3}
.lang{position:absolute;top:22px;inset-inline-end:14px;z-index:3;font:700 13px 'Cairo',sans-serif;color:#fff;background:rgba(255,255,255,.14);border:1px solid rgba(255,255,255,.35);border-radius:20px;padding:4px 14px;cursor:pointer}
.hero h1{position:relative;font-size:21px;font-weight:900;margin:10px 0 0;line-height:1.35}
.hero h1 .en{display:block;font-size:13.5px;font-weight:600;color:#a5e4f5;letter-spacing:.02em}
.unitl{position:relative;margin:6px 0 0;font-size:13px;color:#a5e4f5}
html[lang=en] .hero h1{display:flex;flex-direction:column-reverse}
html[lang=en] .hero h1 .en{font-size:21px;font-weight:900;color:#fff;letter-spacing:0}
html[lang=en] #cn{font-size:13.5px;font-weight:600;color:#a5e4f5}
body.opened .hero{padding-bottom:58px}
body.opened .kids{width:130px}
.card{position:relative;z-index:2;max-width:460px;margin:-42px auto 14px;background:#fff;border-radius:18px;box-shadow:0 10px 30px rgba(2,45,59,.12);padding:20px}
.card h2{font-size:17px;margin:0 0 4px;font-weight:800}
.lead{color:var(--muted);font-size:13px;margin:0 0 12px}
label{display:block;font-weight:700;font-size:13px;margin:0 0 6px}
.row{display:grid;grid-template-columns:1fr 1.5fr 1.15fr;gap:8px}
select,input{font:inherit;font-size:16px;color:var(--ink);background:#fff;border:1.5px solid #bae6fd;border-radius:11px;padding:10px 6px;width:100%;min-width:0}
select:focus-visible,input:focus-visible,.btn:focus-visible,a:focus-visible,.lang:focus-visible{outline:3px solid var(--cy);outline-offset:2px}
#phw{margin-top:12px}
#p4{font-size:22px;letter-spacing:.5em;text-align:center;direction:ltr;padding:8px 8px 8px calc(8px + .5em);font-weight:700}
.btn{font:inherit;font-weight:700;font-size:16px;border:0;border-radius:12px;padding:12px 16px;cursor:pointer;width:100%;margin-top:14px;background:linear-gradient(135deg,#0a5e78,#00b4d8);color:#fff;box-shadow:0 6px 16px rgba(0,180,216,.3)}
.btn:disabled{opacity:.6}
.msg{margin-top:10px;font-size:14px;min-height:20px}.msg.err{color:#b91c1c}
.safe{display:flex;gap:8px;align-items:center;margin-top:12px;font-size:12px;color:var(--muted)}
#view{display:none;max-width:880px;margin:-42px auto 14px;position:relative;z-index:2;padding:0 10px}
.bar{background:#fff;border-radius:14px;box-shadow:0 6px 20px rgba(2,45,59,.1);padding:10px 12px;margin-bottom:10px;display:flex;gap:10px;flex-wrap:wrap;align-items:center}
.bar .btn{width:auto;margin:0;padding:9px 14px;font-size:14px}
.bar .meta{flex:1;font-size:13px;color:var(--muted)}.bar .meta b{color:var(--ink)}
#hint{display:none;color:var(--muted);font-size:12.5px;margin:-4px 4px 8px}
#wrap{overflow:hidden;background:#fff;border-radius:10px;box-shadow:0 6px 22px rgba(2,45,59,.12)}
#fr{border:0;width:830px;transform-origin:top right;display:block}
html[dir=ltr] #fr{transform-origin:top left}
#nx{display:none;max-width:460px;margin:14px auto;background:linear-gradient(160deg,#fff 0%,#f0fbff 100%);border:1.5px solid #bae6fd;border-radius:18px;padding:12px 14px;box-shadow:0 6px 20px rgba(2,45,59,.07)}
#fx{border:0;width:100%;display:block;height:60px}
.ad{max-width:460px;margin:14px auto;background:linear-gradient(160deg,#fff 0%,#f0fbff 100%);border:1.5px solid #bae6fd;border-radius:18px;padding:18px;box-shadow:0 6px 20px rgba(2,45,59,.07)}
.ad .tag{display:inline-block;background:#f59e0b;color:#fff;font-size:11px;font-weight:800;border-radius:20px;padding:2px 10px;margin-bottom:6px}
.ad h2{margin:0 0 8px;font-size:17px;font-weight:900;color:var(--teal)}
.hrs{list-style:none;margin:0;padding:0}
.hrs li{background:#fff;border:1px solid var(--line);border-radius:10px;padding:7px 10px;margin-bottom:6px;font-size:14px;display:grid;grid-template-columns:7.5em 1fr;gap:8px}
html[dir=ltr] .hrs li{grid-template-columns:10.5em 1fr}
.hrs .day{font-weight:700}.hrs .t span{display:block;font-weight:600}
.hrs li.off{opacity:.55}
.ann{background:#fff7ed;border:1px solid #fed7aa;color:#9a3412;border-radius:12px;padding:10px 12px;font-size:14px;font-weight:600;margin:8px 0;line-height:1.7;white-space:pre-line}
.acts{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-top:12px}
.acts a{display:flex;align-items:center;gap:10px;text-decoration:none;border-radius:14px;padding:8px 10px;min-width:0}
.acts .call{background:#fff;border:1.5px solid #bae6fd;color:var(--ink);box-shadow:0 2px 8px rgba(2,45,59,.06)}
.acts .call:active{background:#f0fbff}
.acts .ic{flex:none;width:34px;height:34px;border-radius:50%;display:grid;place-items:center;background:linear-gradient(135deg,#0a5e78,#00b4d8);color:#fff}
.acts .ic svg{width:17px;height:17px}
.acts .tx{display:flex;flex-direction:column;line-height:1.25;min-width:0}
.acts .tx small{font-size:11px;color:var(--muted);font-weight:600}
.acts .tx b{font-size:15.5px;font-weight:800;direction:ltr;unicode-bidi:isolate;letter-spacing:.02em}
.acts .wa{grid-column:1/-1;justify-content:center;background:#16a34a;color:#fff;font-weight:700;font-size:15px;padding:11px 10px;box-shadow:0 6px 16px rgba(22,163,74,.25)}
.acts .wa svg{width:20px;height:20px}
.addr{margin:10px 0 0;font-size:12.5px;color:#475569;line-height:1.7}.addr a{color:var(--teal);font-weight:700}
.rem{display:flex;align-items:center;gap:8px;margin-top:12px;font-size:13px;color:var(--ink);cursor:pointer}
.rem input{width:18px;height:18px;accent-color:#0a5e78}
.bar .acts2{display:flex;gap:8px;flex-wrap:wrap}
.bar .ghost{background:#fff;color:var(--teal);border:1.5px solid #bae6fd;box-shadow:none}
.lnk{background:none;border:0;color:var(--muted);font:inherit;font-size:12px;text-decoration:underline;cursor:pointer;padding:0}
#flu{display:none;max-width:460px;margin:14px auto;border-radius:18px;padding:16px;background:linear-gradient(135deg,#fff7ed,#ffedd5);border:1.5px solid #fdba74;box-shadow:0 6px 20px rgba(234,88,12,.12)}
#flu p{margin:0 0 10px;font-size:15px;font-weight:700;color:#9a3412;line-height:1.7}
#flu a{display:inline-flex;align-items:center;gap:8px;background:#16a34a;color:#fff;text-decoration:none;font-weight:700;border-radius:12px;padding:9px 14px;font-size:14px}
#flu a svg{width:18px;height:18px}
#save{display:none;position:fixed;inset:0;z-index:20;background:rgba(2,45,59,.45);align-items:flex-end;justify-content:center}
#save .sh{background:#fff;width:100%;max-width:480px;border-radius:20px 20px 0 0;padding:18px 18px 24px;box-shadow:0 -10px 30px rgba(0,0,0,.2)}
#save h3{margin:0 0 6px;font-size:17px}#save p{margin:6px 0;font-size:13.5px;color:#334155;line-height:1.7}
#save .row2{display:flex;gap:8px;margin:10px 0}#save .row2 .btn{margin:0}
#save .how{background:#f0fbff;border:1px solid var(--line);border-radius:12px;padding:8px 12px;margin-top:8px}
@media (prefers-reduced-motion:no-preference){#flu.in{animation:fade .6s ease .2s both}}
footer{text-align:center;font-size:11px;color:#94a3b8;padding:14px 12px 26px;line-height:1.9}
footer .fc{color:#64748b;font-weight:600}
footer .fd{color:#0a5e78;font-weight:700;font-size:11.5px}
footer .fr{font-size:10.5px}
@media (prefers-reduced-motion:no-preference){
 .kids{animation:rise .8s cubic-bezier(.2,.8,.2,1) .15s both}
 @keyframes rise{from{opacity:0;transform:translateY(26px) scaleY(.9)}60%{opacity:1;transform:translateY(-6px) scaleY(1.03)}to{opacity:1;transform:none}}
 .ul{animation:pop .5s cubic-bezier(.3,1.5,.5,1) .7s both}
 @keyframes pop{from{opacity:0;transform:scale(.4)}to{opacity:1;transform:none}}
 .hero h1,.unitl{animation:fade .6s ease .75s both}
 .card,.ad{animation:fade .6s ease .9s both}
 @keyframes fade{from{opacity:0;transform:translateY(10px)}to{opacity:1;transform:none}}
 .kids:hover{animation:wave .9s ease}
 @keyframes wave{30%{transform:translateY(-8px)}60%{transform:translateY(2px)}}
 #view.in{animation:fade .5s ease both}
}
</style></head><body>
<header class="hero">
  <button class="lang" id="lang" type="button" lang="en">English</button>
  <img class="ul" id="lui" alt="وحدة التطعيمات" hidden>
  <img class="kids ph" id="lci" alt="مركز الإسكندرية لطب الأطفال">
  <h1><span id="cn">مركز الإسكندرية لطب الأطفال</span><span class="en" lang="en">Alexandria Pediatric Center</span></h1>
  <p class="unitl" data-t="unit">وحدة التطعيمات</p>
</header>

<main>
<section id="ask" style="padding:0 14px">
 <div class="card">
  <h2 data-t="t1">شهادة تطعيمات طفلك</h2>
  <p class="lead" id="lead" data-t="lead">اكتب تاريخ ميلاد الطفل عشان تفتح الشهادة.</p>
  <label for="d" data-t="dob">تاريخ الميلاد</label>
  <div class="row">
    <select id="d" aria-label="اليوم"><option value="">اليوم</option></select>
    <select id="mo" aria-label="الشهر"><option value="">الشهر</option></select>
    <select id="y" aria-label="السنة"><option value="">السنة</option></select>
  </div>
  <div id="phw" hidden>
    <label for="p4" data-t="p4">آخر ٤ أرقام من الموبايل المسجّل في المركز</label>
    <input id="p4" inputmode="numeric" autocomplete="off" maxlength="4" placeholder="----"></div><div id="cdw" hidden><label for="cd" data-t="cdl">كود العيلة</label><input id="cd" inputmode="numeric" autocomplete="off" maxlength="6" placeholder="------">
  </div>
  <label class="rem"><input type="checkbox" id="remember"><span data-t="remember">افتكرني على الموبايل ده</span></label>
  <button class="btn" id="go" data-t="go">افتح الشهادة</button>
  <div class="msg" id="msg" role="status"></div>
 </div>
 <p class="safe" style="max-width:460px;margin:0 auto;padding:0 18px"><span aria-hidden="true">🔒</span><span data-t="safe">الشهادة محمية، ومتاحة لفترة محدودة من تاريخ إصدارها.</span></p>
</section>

<section id="home" hidden style="padding:0 14px">
 <div class="card" style="text-align:center">
  <h2 style="font-size:21px;margin:0 0 6px" data-t="hh">شهادات التطعيم</h2>
  <p class="lead" style="margin:0" data-t="hp">امسح الكود (QR) اللي على شهادة طفلك بكاميرا الموبايل عشان تفتحها.</p>
 </div>
</section>

<section id="view">
  <div class="bar"><div class="meta" id="info"></div><div class="acts2"><button class="btn ghost" id="savebtn" data-t="save">📲 احفظ على الموبايل</button><button class="btn" id="pdf" data-t="pdf">حفظ PDF أو طباعة</button></div></div>
  <p id="hint" data-t="hint">في نافذة الطباعة اختار «حفظ كـ PDF» أو «Save as PDF».</p>
  <div id="wrap"><iframe id="fr" sandbox="allow-same-origin allow-modals" title="الشهادة"></iframe></div>
</section>
<section id="flu"><p id="flutx"></p><a id="flua" target="_blank" rel="noopener"></a></section>
<section id="nx"><iframe id="fx" sandbox="allow-same-origin" title="التطعيمات الجاية"></iframe></section>

<section class="ad" id="ad" hidden>
 <div>
  <span class="tag" data-t="unit">وحدة التطعيمات</span>
  <h2 data-t="hrs">مواعيد التطعيم في المركز</h2>
  <ul class="hrs" id="hrs"></ul>
  <div class="ann" id="ann" hidden></div>
  <div class="acts" id="acts"></div>
  <p class="addr" id="addr" hidden></p>
 </div>
</section>
</main>
<div id="save"><div class="sh">
  <h3 data-t="sv_t">📲 احفظ الصفحة على الموبايل</h3>
  <p data-t="sv_p">عشان تفتحها بعدين بسهولة من غير ما تدوّر على اللينك.</p>
  <div class="row2"><button class="btn" id="svshare" data-t="sv_share">مشاركة / حفظ</button><button class="btn ghost" id="svcopy" data-t="sv_copy">نسخ اللينك</button></div>
  <div class="how"><p id="svhow"></p></div>
  <p style="text-align:center;margin-top:12px"><button class="lnk" id="svclose" data-t="close">قفل</button></p>
</div></div>
<footer><div class="fc">مركز الإسكندرية لطب الأطفال · Alexandria Pediatric Center</div>
<div class="fd"><span data-t="dev">تطوير: م/ محمد خفاجة</span></div>
<div class="fr">© <span id="yr">2026</span> <span data-t="rights">جميع الحقوق محفوظة — النظام ملكية فكرية لـ م/ محمد خفاجة</span></div></footer>
<script>
(function(){
  const $ = s => document.getElementById(s)
  const PH='<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M6.6 10.8a15.1 15.1 0 0 0 6.6 6.6l2.2-2.2a1 1 0 0 1 1-.25 11.4 11.4 0 0 0 3.6.57 1 1 0 0 1 1 1V20a1 1 0 0 1-1 1A17 17 0 0 1 3 4a1 1 0 0 1 1-1h3.5a1 1 0 0 1 1 1c0 1.25.2 2.45.57 3.57a1 1 0 0 1-.25 1z"/></svg>', WA='<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M12 2a10 10 0 0 0-8.6 15.1L2 22l5-1.3A10 10 0 1 0 12 2zm0 18.2a8.2 8.2 0 0 1-4.2-1.2l-.3-.2-3 .8.8-2.9-.2-.3A8.2 8.2 0 1 1 12 20.2zm4.5-6.1c-.25-.12-1.47-.72-1.7-.8-.23-.09-.4-.13-.56.12-.17.25-.64.8-.79.97-.14.16-.29.18-.54.06a6.7 6.7 0 0 1-3.3-2.9c-.25-.43.25-.4.71-1.33.08-.16.04-.3-.02-.43-.06-.12-.56-1.35-.77-1.85-.2-.48-.4-.42-.56-.42h-.48a.92.92 0 0 0-.66.31 2.8 2.8 0 0 0-.87 2.07 4.8 4.8 0 0 0 1 2.56 11 11 0 0 0 4.2 3.7c1.56.68 2.18.73 2.96.62.48-.07 1.47-.6 1.68-1.18.2-.58.2-1.08.14-1.18-.06-.1-.23-.17-.48-.29z"/></svg>'
  const T = {ar:{unit:'وحدة التطعيمات',t1:'🔒 شهادة التطعيمات الرسمية',lead:'اكتب تاريخ ميلاد الطفل عشان تفتح الشهادة.',lead2:'اكتب تاريخ ميلاد الطفل وآخر ٤ أرقام من الموبايل عشان تفتح الشهادة.',dob:'تاريخ الميلاد',p4:'آخر ٤ أرقام من الموبايل المسجّل في المركز',go:'افتح الشهادة',safe:'الصفحة محمية ومتاحة لفترة محدودة. وبنسجّل عدد مرات الفتح والبلد بشكل تقريبي عشان نحسّن الخدمة.',remember:'افتكرني على الموبايل ده',save:'📲 احفظ على الموبايل',sv_t:'📲 احفظ الصفحة على الموبايل',sv_p:'عشان تفتحها بعدين بسهولة من غير ما تدوّر على اللينك.',sv_share:'مشاركة / حفظ',sv_copy:'نسخ اللينك',copied:'اتنسخ اللينك ✓',close:'قفل',sv_ios:'على الآيفون: دوس زرار المشاركة (المربع اللي فيه سهم) في Safari، وبعدين «إضافة إلى الشاشة الرئيسية».',sv_and:'على أندرويد: من قايمة ⋮ في Chrome اختار «إضافة إلى الشاشة الرئيسية».',forget:'انسى الموبايل ده',dev:'تطوير: م/ محمد خفاجة',rights:'جميع الحقوق محفوظة — النظام ملكية فكرية لـ م/ محمد خفاجة',profile:'ملف تطعيمات ',family:'ملف تطعيمات ',t1f:'🔒 ملف تطعيمات أولادك',go_f:'افتح ملف الأولاد',lead_f:'اكتب تاريخ ميلاد أي طفل من أولادك عشان تفتح الملف.',lead_f2:'اكتب تاريخ ميلاد أي طفل من أولادك وآخر ٤ أرقام من الموبايل عشان تفتح الملف.',lead_c:'اكتب كود العيلة (٦ أرقام) اللي وصلك في رسالة المركز.',cdl:'كود العيلة',need6:'الكود ٦ أرقام',badcode:'الكود مش صحيح',phint:'الموبايل المسجّل:',rq_wait:'⏳ بنبعت الطلب…',rq_ok:'✅ الطلب وصل للمركز — هنبلغكم لما الشهادة تجهز',rq_many:'فيه طلبات كتير — كلّموا المركز',rq_fail:'الطلب ما اتبعتش — جرّبوا تاني',updated:d=>'آخر تحديث '+d,go_p:'افتح ملف التطعيمات',t1p:'🔒 ملف تطعيمات طفلك',hh:'شهادات التطعيم',hp:'امسح الكود (QR) اللي على شهادة طفلك بكاميرا الموبايل عشان تفتحها.',pdf:'⬇️ حفظ PDF / طباعة',hint:'في نافذة الطباعة اختار «حفظ كـ PDF».',hrs:'🗓️ مواعيد التطعيم في المركز',dd:'اليوم',mm:'الشهر',yy:'السنة',
      months:['يناير','فبراير','مارس','أبريل','مايو','يونيو','يوليو','أغسطس','سبتمبر','أكتوبر','نوفمبر','ديسمبر'],
      badlink:'اللينك ناقص. امسح الكود اللي على الشهادة تاني.',gone:'الشهادة دي مش متاحة أونلاين، مدتها خلصت أو اتلغت. اطلب نسخة من المركز.',pick:'اختار اليوم والشهر والسنة.',need4:'اكتب آخر ٤ أرقام من الموبايل.',opening:'بنفتح الشهادة…',
      bad:'البيانات مش مطابقة',baddob:'تاريخ الميلاد مش مطابق',left:n=>'فاضل '+n+' محاولات.',many:n=>'محاولات كتير. جرّب تاني بعد '+n+' دقيقة.',fail:'الشهادة ما اتفتحتش. جرّب تاني.',tamper:'الشهادة دي فيها مشكلة. اطلب نسخة من المركز.',
      no:'شهادة رقم ',until:d=>'متاحة أونلاين لحد '+d,loc:'ar-EG',wa:'احجز على واتساب',call:'اتصل',mob:'موبايل',land:'تليفون أرضي',map:'افتح الخريطة',other:'English'},
    en:{unit:'Vaccination Unit',t1:'🔒 Official vaccination certificate',lead:"Enter your child's date of birth to open the certificate.",lead2:"Enter your child's date of birth and the last 4 digits of your mobile number to open the certificate.",dob:'Date of birth',p4:'Last 4 digits of the mobile number registered at the center',go:'Open certificate',safe:'This page is protected and available for a limited time. We record how many times it is opened and the approximate country to improve the service.',remember:'Remember me on this phone',save:'📲 Save to phone',sv_t:'📲 Save this page to your phone',sv_p:'So you can open it later without looking for the link.',sv_share:'Share / Save',sv_copy:'Copy link',copied:'Link copied ✓',close:'Close',sv_ios:'On iPhone: tap the Share button (square with an arrow) in Safari, then "Add to Home Screen".',sv_and:'On Android: from the ⋮ menu in Chrome choose "Add to Home screen".',forget:'Forget this phone',dev:'Designed & developed by Eng. Mohammed Khafaga',rights:'All rights reserved. System intellectual property of Eng. Mohammed Khafaga.',profile:'Vaccination record of ',family:'Vaccination record: ',t1f:"🔒 Your children's vaccination record",go_f:'Open the record',lead_f:'Enter the date of birth of any of your children to open the record.',lead_f2:'Enter the date of birth of any of your children and the last 4 digits of your mobile number to open the record.',lead_c:'Enter the 6-digit family code from the message the center sent you.',cdl:'Family code',need6:'The code is 6 digits',badcode:'The code is not correct',phint:'Registered mobile:',rq_wait:'⏳ Sending…',rq_ok:'✅ Request received — we will let you know when it is ready',rq_many:'Too many requests — please call the center',rq_fail:'The request was not sent — try again',updated:d=>'Last updated '+d,go_p:'Open vaccination record',t1p:"🔒 Your child's vaccination record",hh:'Vaccination certificates',hp:"Scan the QR code on your child's certificate with your phone camera to open it.",pdf:'⬇️ Save PDF / Print',hint:'In the print window, choose "Save as PDF".',hrs:'🗓️ Vaccination hours',dd:'Day',mm:'Month',yy:'Year',
      months:['January','February','March','April','May','June','July','August','September','October','November','December'],
      badlink:'This link is incomplete. Scan the code on the certificate again.',gone:'This certificate is no longer available online. Ask the center for a copy.',pick:'Choose the day, month and year.',need4:'Enter the last 4 digits of your mobile number.',opening:'Opening the certificate…',
      bad:"The details don't match",baddob:"The date of birth doesn't match",left:n=>n+' attempts left.',many:n=>'Too many attempts. Try again in '+n+' minutes.',fail:"The certificate didn't open. Try again.",tamper:'This certificate is damaged. Ask the center for a copy.',
      no:'Certificate ',until:d=>'Available online until '+d,loc:'en-GB',wa:'Book on WhatsApp',call:'Call',mob:'Mobile',land:'Landline',map:'Open map',other:'عربي'}}
  let L = 'ar'
  try{ L = localStorage.getItem('apc_lang') || ((navigator.language||'').toLowerCase().startsWith('ar')?'ar':'en') }catch(e){}
  if(!T[L]) L='ar'
  const t = k => T[L][k]
  const EN_W = {'السبت':'Saturday','الأحد':'Sunday','الاحد':'Sunday','الاثنين':'Monday','الإثنين':'Monday','الثلاثاء':'Tuesday','الأربعاء':'Wednesday','الاربعاء':'Wednesday','الخميس':'Thursday','الجمعة':'Friday','إجازة':'Closed','اجازة':'Closed','مغلق':'Closed','إلى':'to','ص':'AM','م':'PM'}
  const enTxt = s => String(s).replace(/[٠-٩]/g,d=>'٠١٢٣٤٥٦٧٨٩'.indexOf(d)).replace(/[\\u0600-\\u06FF]+/g,w=>EN_W[w]||w)
  const tr = s => L==='en' ? enTxt(s) : s
  let brand = null, lastMsg = null, shown = null, KIND = '', PAY = null
  $('yr').textContent = new Date().getFullYear()
  function applyLang(){
    document.documentElement.lang = L; document.documentElement.dir = L==='ar'?'rtl':'ltr'
    document.querySelectorAll('[data-t]').forEach(e=>{ e.textContent = t(e.dataset.t) })
    setLead(); if(KIND==='f'){ const h=document.querySelector('[data-t="t1"]'); if(h) h.textContent=t('t1f'); $('go').textContent=t('go_f') }
    if(KIND==='p'){ const h=document.querySelector('[data-t="t1"]'); if(h) h.textContent=t('t1p'); $('go').textContent=t('go_p') }
    if(PAY) renderExtra()
    $('lang').textContent = t('other'); $('lang').lang = L==='ar'?'en':'ar'
    $('d').options[0].text=t('dd'); $('mo').options[0].text=t('mm'); $('y').options[0].text=t('yy')
    T[L].months.forEach((m,i)=>{ const o=$('mo').options[i+1]; if(o) o.text=(i+1)+' '+m })
    document.title = L==='ar' ? 'شهادة التطعيمات | مركز الإسكندرية لطب الأطفال' : 'Vaccination certificate | Alexandria Pediatric Center'
    if(brand) renderBrand()
    if(lastMsg) msg(lastMsg[0](), lastMsg[1])
    if(shown) renderInfo()
  }
  $('lang').onclick = () => { L = L==='ar'?'en':'ar'; try{ localStorage.setItem('apc_lang',L) }catch(e){}; applyLang() }
  let needPh = 0, needCode = 0, SEC = '', HINT = ''; async function reqCert(b){ if(b.disabled||!SEC) return; b.disabled=true; b.textContent=t('rq_wait'); try{ const pid=location.pathname.split('/')[2]; const ck=[...new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode('apc-dob:'+pid+':'+SEC)))].map(x=>x.toString(16).padStart(2,'0')).join(''); const r=await fetch('/api/'+KIND+'/'+pid+'/req',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({check:ck, ref:b.dataset.ref||'', lang:L})}); b.textContent=t(r.ok?'rq_ok':r.status===429?'rq_many':'rq_fail'); if(!r.ok) b.disabled=false }catch(e){ b.textContent=t('rq_fail'); b.disabled=false } } function setLead(){ if(needCode) $('lead').textContent = t('lead_c'); else if(KIND==='f') $('lead').textContent = t(needPh ? 'lead_f2' : 'lead_f'); else if(needPh) $('lead').textContent = t('lead2'); if(HINT && $('p4h')) $('p4h').textContent = t('phint') + ' ' + HINT + '••••••••' }
  const el = (t,c,x) => { const e=document.createElement(t); if(c) e.className=c; if(x!=null) e.textContent=x; return e }
  const clean = s => String(s||'').replace(/[\\u{1F300}-\\u{1FAFF}\\u{2600}-\\u{27BF}\\u{2B00}-\\u{2BFF}️]/gu,'').replace(/\\s+/g,' ').trim()
  function renderBrand(){
    const b=brand
    if(b.logo_center){ $('lci').src=b.logo_center; $('lci').classList.remove('ph') }
    if(b.logo_unit){ $('lui').src=b.logo_unit; $('lui').hidden=false }
    if(b.name) $('cn').textContent=b.name
    $('hrs').textContent=''; $('acts').textContent=''
    const hrs=(b.hours||'').split('|').map(x=>x.trim()).filter(Boolean)
    hrs.forEach(h=>{
      const s=clean(h), i=s.indexOf(':')
      const li=el('li')
      const day=i>0?s.slice(0,i).trim():'', rest=i>0?s.slice(i+1).trim():s
      li.appendChild(el('span','day',tr(day.replace(/\\s*[–-]\\s*/,' – '))))
      const tt=el('span','t'); rest.split(/\\s*[·،,]\\s*/).filter(Boolean).forEach(x=>tt.appendChild(el('span','',tr(x.replace(/\\s*◀\\s*/g,' إلى ')))))
      li.appendChild(tt)
      if(/إجازة|اجازة|مغلق/.test(rest)) li.className='off'
      $('hrs').appendChild(li)
    })
    if(b.announce){ $('ann').textContent=clean(b.announce); $('ann').lang='ar'; $('ann').dir='rtl'; $('ann').hidden=false }
    ;(b.phones||[]).map(p=>{ p=String(p).replace(/[^0-9+]/g,''); return /^[1-9][0-9]{6,7}$/.test(p)?'03'+p:p }).forEach((ph,i)=>{ const a=el('a','call'); a.href='tel:'+ph; a.setAttribute('aria-label',t('call')+' '+ph)
      a.innerHTML='<span class="ic">'+PH+'</span><span class="tx"><small></small><b></b></span>'; a.querySelector('small').textContent=t(ph.startsWith('01')?'mob':'land'); a.querySelector('b').textContent=ph; $('acts').appendChild(a) })
    if(b.whatsapp){ const a=el('a','wa'); a.innerHTML=WA; a.appendChild(el('span','',t('wa'))); a.href='https://wa.me/'+b.whatsapp; a.target='_blank'; a.rel='noopener'; $('acts').appendChild(a) }
    if(b.address){ $('addr').textContent='📍 '+b.address+' '; $('addr').hidden=false
      if(b.map){ const a=el('a','',t('map')); a.href=b.map; a.target='_blank'; a.rel='noopener'; $('addr').appendChild(a) } }
    if(hrs.length||b.announce||(b.phones||[]).length||b.whatsapp) $('ad').hidden=false
    if(PAY) renderExtra()
  }
  fetch('/api/brand').then(r=>r.json()).then(b=>{ if(!b) return; brand=b; renderBrand() }).catch(()=>{})
  const parts = location.pathname.split('/').filter(Boolean)
  KIND = parts[0]
  if(KIND!=='c' && KIND!=='p' && KIND!=='f'){ $('ask').hidden=true; $('home').hidden=false; applyLang(); return }
  const id = parts[1]
  const SK = 'apc_s_'+KIND+id
  const key = (location.hash||'').slice(1)
  const msg = (x,err) => { $('msg').textContent=x; $('msg').className='msg'+(err?' err':'') }
  const say = (f,err) => { lastMsg=[f,err]; msg(f(),err) }
  for(let i=1;i<=31;i++) $('d').add(new Option(i,String(i).padStart(2,'0')))
  for(let i=1;i<=12;i++) $('mo').add(new Option(String(i),String(i).padStart(2,'0')))
  const Y=new Date().getFullYear(); for(let y=Y;y>=Y-25;y--) $('y').add(new Option(y,String(y)))
  applyLang()
  if(!/^[0-9a-f]{32}$/.test(key)){ say(()=>t('badlink'),true); $('go').disabled=true; return }
  let saved = ''; try{ saved = localStorage.getItem(SK)||'' }catch(e){}
  if(saved) $('remember').checked = true
  fetch('/api/'+KIND+'/'+id+'/meta').then(r=>r.status===404?{gone:1}:r.json()).then(x=>{
    if(x.gone){ say(()=>t('gone'),true); $('go').disabled=true; try{ localStorage.removeItem(SK) }catch(e){}; return }
    if(x.code){ needCode=1; $('cdw').hidden=false; const dl=document.querySelector('label[for="d"]'); if(dl) dl.hidden=true; $('d').parentNode.hidden=true } else if(x.ph){ needPh=1; $('phw').hidden=false; if(x.hint){ HINT=x.hint; const hd=document.createElement('div'); hd.id='p4h'; hd.style.cssText='font-size:12.5px;color:#64748b;margin-top:6px'; $('phw').appendChild(hd) } } setLead()
    if(saved) doOpen(saved, true)
  }).catch(()=>{})
  const digits = s => String(s||'').replace(/[٠-٩]/g,d=>'٠١٢٣٤٥٦٧٨٩'.indexOf(d)).replace(/[۰-۹]/g,d=>'۰۱۲۳۴۵۶۷۸۹'.indexOf(d)).replace(/[^0-9]/g,'')
  const hex = h => new Uint8Array(h.match(/../g).map(x=>parseInt(x,16)))
  const enc = s => new TextEncoder().encode(s)
  const cat = (...a) => { const n=a.reduce((s,x)=>s+x.length,0), o=new Uint8Array(n); let p=0; a.forEach(x=>{o.set(x,p);p+=x.length}); return o }
  const sha = async b => new Uint8Array(await crypto.subtle.digest('SHA-256', b))
  const toHex = b => [...b].map(x=>x.toString(16).padStart(2,'0')).join('')
  $('go').onclick = () => { if(needCode){ const c = digits($('cd').value); if(c.length!==6){ say(()=>t('need6'),true); return } doOpen('code:'+c, false); return }
    const dob = $('y').value && $('mo').value && $('d').value ? $('y').value+'-'+$('mo').value+'-'+$('d').value : ''
    if(!dob){ say(()=>t('pick'),true); return }
    const p4 = digits($('p4').value)
    if(needPh && p4.length!==4){ say(()=>t('need4'),true); return }
    doOpen(needPh ? dob+'|'+p4 : dob, false)
  }
  async function doOpen(sec, auto){
    $('go').disabled=true; say(()=>t('opening'))
    try{
      const check = toHex(await sha(enc('apc-dob:'+id+':'+sec)))
      const r = await fetch('/api/'+KIND+'/'+id+'/open',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({check, lang:L})})
      const j = await r.json().catch(()=>({}))
      if(r.status===401){ if(auto){ try{ localStorage.removeItem(SK) }catch(e){}; say(()=>'',false) } else say(()=>t(needCode?'badcode':needPh?'bad':'baddob')+'. '+T[L].left(j.left??''),true); $('go').disabled=false; return }
      if(r.status===429){ say(()=>T[L].many(j.minutes||15),true); $('go').disabled=false; return }
      if(r.status===404){ say(()=>t('gone'),true); return }
      if(!r.ok){ say(()=>t('fail'),true); $('go').disabled=false; return }
      SEC = sec; let k = await sha(cat(hex(key), enc(sec))); if(j.w){ const wm = await sha(cat(enc('apc-wrap'), k)), wv = hex(j.w), ck = new Uint8Array(32); for(let i=0;i<32;i++) ck[i] = wv[i] ^ wm[i]; k = ck }
      const nonce = hex(j.nonce), ct = Uint8Array.from(atob(j.ct), c=>c.charCodeAt(0))
      const mk = await crypto.subtle.importKey('raw', await sha(cat(enc('apc-mac'),k)), {name:'HMAC',hash:'SHA-256'}, false, ['verify'])
      if(!await crypto.subtle.verify('HMAC', mk, hex(j.tag), cat(nonce,ct))){ say(()=>t('tamper'),true); return }
      const ks = shake256.array(cat(enc('apc-ks'),k,nonce), ct.length*8)
      const pt = new Uint8Array(ct.length); for(let i=0;i<ct.length;i++) pt[i]=ct[i]^ks[i]
      let doc = new TextDecoder().decode(pt), o = {cert:doc}
      if(doc.startsWith('{"v":')){ try{ o=JSON.parse(doc) }catch(e){ o={cert:doc} } }
      try{ if($('remember').checked) localStorage.setItem(SK, sec); else localStorage.removeItem(SK) }catch(e){}
      show(o, j)
    }catch(e){ say(()=>t('fail'),true); $('go').disabled=false }
  }
  function renderExtra(){
    const html = (L==='en' && PAY.extra_en) ? PAY.extra_en : (PAY.extra||'')
    const fx=$('fx'); $('nx').style.display = html ? 'block' : 'none'
    if(html && fx.dataset.l!==L){ fx.dataset.l=L; fx.srcdoc=html }
    const flu = brand && +brand.flu_on && PAY.flu
    $('flu').style.display = flu ? 'block' : 'none'
    if(flu){ $('flu').classList.add('in'); $('flutx').textContent = (L==='en'?brand.flu_en:brand.flu_ar)||''
      const a=$('flua'); if(brand.whatsapp){ a.style.display=''; a.href='https://wa.me/'+brand.whatsapp; a.innerHTML=WA; a.appendChild(el('span','',t('wa'))) } else a.style.display='none' }
  }
  function renderInfo(){ const j=shown, info=$('info'); info.textContent=''
    if(KIND==='p'||KIND==='f'){ info.appendChild(document.createTextNode(t(KIND==='f'?'family':'profile'))); const nb=el('b','',PAY.name||''); info.appendChild(nb)
      if(PAY.updated){ info.appendChild(el('br')); info.appendChild(document.createTextNode(T[L].updated(PAY.updated))) } }
    else { info.appendChild(document.createTextNode(t('no'))); const bd=el('b'); bd.dir='ltr'; bd.textContent=j.cert||''; info.appendChild(bd)
      info.appendChild(el('br')); info.appendChild(document.createTextNode(T[L].until(new Date(j.exp*1000-864e5).toLocaleDateString(t('loc'))))) }
    let rm=false; try{ rm=!!localStorage.getItem(SK) }catch(e){}
    if(rm){ info.appendChild(el('br')); const f=el('button','lnk',t('forget')); f.onclick=()=>{ try{ localStorage.removeItem(SK) }catch(e){}; f.remove() }; info.appendChild(f) } }
  function show(o, j){
    PAY = o
    document.body.classList.add('opened')
    $('ask').hidden=true; $('view').style.display='block'; $('view').classList.add('in')
    shown=j; renderInfo(); renderExtra()
    const fr=$('fr'), doc=o.cert||''
    $('wrap').style.display = doc ? '' : 'none'; $('pdf').style.display = doc ? '' : 'none'
    if(doc){ fr.srcdoc=doc
      const fit=()=>{ try{ const w=$('wrap').clientWidth, s=Math.min(1,w/830), h=fr.contentDocument.documentElement.scrollHeight
        fr.style.height=h+'px'; fr.style.transform='scale('+s+')'; $('wrap').style.height=(h*s)+'px' }catch(e){} }
      fr.onload=()=>{ fit(); setTimeout(fit,600); setTimeout(fit,1800) }; addEventListener('resize',fit) }
    const fx=$('fx'), fh=()=>{ try{ fx.style.height=(fx.contentDocument.documentElement.scrollHeight+4)+'px' }catch(e){} }
    fx.onload=()=>{ fh(); setTimeout(fh,700); setTimeout(fh,2000); try{ fx.contentDocument.addEventListener('toggle',()=>{ fx.style.height='0px'; fh() },true); fx.contentDocument.querySelectorAll('[data-ref],[data-go]').forEach(b=>b.onclick=()=>{ if(b.dataset.go) location.href=b.dataset.go; else reqCert(b) }) }catch(e){} }; addEventListener('resize',fh)
    $('pdf').onclick=()=>{ $('hint').style.display='block'; try{ fr.contentWindow.focus(); fr.contentWindow.print() }catch(e){ print() } }
    scrollTo(0,0)
  }
  const ios = /iPhone|iPad|iPod/i.test(navigator.userAgent)
  $('savebtn').onclick=()=>{ $('svhow').textContent = ios ? t('sv_ios') : t('sv_and'); $('svshare').style.display = navigator.share ? '' : 'none'; $('save').style.display='flex' }
  $('svclose').onclick=()=>{ $('save').style.display='none' }
  $('save').onclick=e=>{ if(e.target===$('save')) $('save').style.display='none' }
  $('svshare').onclick=()=>{ try{ navigator.share({title:document.title, url:location.href}) }catch(e){} }
  $('svcopy').onclick=async()=>{ try{ await navigator.clipboard.writeText(location.href) }catch(e){ const ta=el('textarea'); ta.value=location.href; document.body.appendChild(ta); ta.select(); try{document.execCommand('copy')}catch(_){}; ta.remove() }
    $('svcopy').textContent=t('copied'); setTimeout(()=>$('svcopy').textContent=t('sv_copy'),2000) }
})()
</script></body></html>
`
