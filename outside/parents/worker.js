// صفحة الأهل برّه العيادة — Cloudflare Worker واحد لكل عيادة (PARENTS_ONLINE_PLAN.md).
//
// البرنامج جوّه العيادة هو اللي بيرفع، وبيرفع صفحات متشفّرة بس. الـ Worker ده
// مايقدرش يقرا أي صفحة: مفتاح اللينك في الجزء اللي بعد # (المتصفح مابيبعتهوش)،
// وسر العيلة (تاريخ الميلاد وآخر ٤ أرقام) مابيطلعش من الموبايل خالص —
// المتصفح بيحسب منه «check» ويبعته، والـ Worker بيقارنه علشان يعدّ الغلط ويقفل.
//
// التشفير: PBKDF2-SHA512 ← HKDF-SHA256 ← AES-256-GCM، كله بـ crypto.subtle من غير
// أي مكتبة من برّه. نفس الحسبة في app/utils/parents_crypto.py بالظبط.
//
// المسارات:
//   من البرنامج (Authorization: Bearer <UPLOAD_TOKEN>):
//     GET  /api/ping                 الاتصال والـ KV ونسخة الملف ده
//     PUT  /api/<kind>/<id>          يرفع صفحة متشفّرة      kind = p | f | c | rx | r
//     DELETE /api/<kind>/<id>        يقفل صفحة
//     PUT  /api/brand                صفحة العيادة (الاسم، اللوجو، المواعيد…) — مش سر
//     GET  /api/stats                عدادات الفتح (من غير IP)
//   من موبايل الأهل:
//     GET  /api/brand
//     GET  /api/<kind>/<id>/meta     طريقة الدخول + التلميح + الـ salt
//     POST /api/<kind>/<id>/open     { check } ← المحتوى المتشفّر. ٥ غلطات = ربع ساعة، و٢٠ في اليوم
//     POST /api/(p|f)/<id>/req       { check, t, k } طلب من العيادة (أ-٥): نفس الـ check، ٦ مستنيين بالكتير، ٣٠ يوم
//   والبرنامج بيسحب الطلبات:  GET /api/reqs  ·  DELETE /api/reqs { keys }
//     GET  /<kind>/<id>              الصفحة نفسها (عربي/إنجليزي)

export const VERSION = 'pp-3'

const KINDS = ['p', 'f', 'c', 'rx', 'r']
const ID_RE = /^[A-Za-z0-9_-]{8,40}$/
const MAX_TRIES = 5
const LOCK_SECONDS = 900
const DAY_TRIES = 20
const MIN_IT = 200000
const MAX_IT = 2000000
const MAX_CT = 4 * 1024 * 1024
const MAX_BRAND = 600 * 1024
const RELS = ['father', 'mother', 'guardian', 'self', 'other']
const MODES = ['dob_phone', 'dob', 'code']
const B64 = /^[A-Za-z0-9+/]+={0,2}$/
// طلبات الأهل (أ-٥): نوع الطلب بس بيتخزن مكشوف — من غير اسم ولا ملاحظة.
// والطفل في صفحة العيلة بـ «k»: رمز البرنامج بيعمله من رقم الطفل ومفتاحه، ومايكشفش حاجة.
const REQ_TYPES = ['cert', 'vrep', 'med']
const MAX_REQS = 6
const REQ_TTL = 86400 * 30

const SEC_HEADERS = {
  'Cache-Control': 'no-store',
  'X-Robots-Tag': 'noindex, nofollow',
  'Referrer-Policy': 'no-referrer',
  'X-Content-Type-Options': 'nosniff',
}
const PAGE_HEADERS = {
  ...SEC_HEADERS,
  'Content-Security-Policy': "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: 'self'; connect-src 'self'; frame-src 'self' about:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
  'X-Frame-Options': 'DENY',
}

function json(obj, status = 200) {
  return new Response(JSON.stringify(obj), { status, headers: { 'Content-Type': 'application/json; charset=utf-8', ...SEC_HEADERS } })
}
function html(body, status = 200) {
  return new Response(body, { status, headers: { 'Content-Type': 'text/html; charset=utf-8', ...PAGE_HEADERS } })
}

// مقارنة المفتاح في وقت ثابت.
function authed(req, env) {
  const t = env.UPLOAD_TOKEN || ''
  if (t.length < 24) return false
  const a = req.headers.get('Authorization') || '', b = 'Bearer ' + t
  if (a.length !== b.length) return false
  let diff = 0
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i)
  return diff === 0
}

const b64len = s => (typeof s === 'string' && B64.test(s)) ? Math.floor(s.length * 3 / 4) - (s.endsWith('==') ? 2 : s.endsWith('=') ? 1 : 0) : -1

// اللي البرنامج بيرفعه: كله متشفّر أو مقصود يتشاف (الـ salt والعدد والتلميح والانتهاء).
export function cleanRecord(b, now) {
  if (!b || b.v !== 1) return null
  if (!MODES.includes(b.mode)) return null
  if (b64len(b.salt) !== 16 || b64len(b.nonce) !== 12) return null
  const ctLen = b64len(b.ct)
  if (ctLen < 17 || ctLen > MAX_CT) return null
  const it = Number(b.it)
  if (!Number.isInteger(it) || it < MIN_IT || it > MAX_IT) return null
  const exp = Number(b.exp)
  if (!Number.isInteger(exp) || exp < now + 120 || exp > now + 86400 * 800) return null
  if (!Array.isArray(b.wraps) || !b.wraps.length || b.wraps.length > 32) return null
  const wraps = []
  for (const w of b.wraps) {
    if (!w || typeof w.check !== 'string' || !/^[0-9a-f]{64}$/.test(w.check) || b64len(w.w) !== 60) return null
    wraps.push({ check: w.check, w: w.w })
  }
  const hint = (Array.isArray(b.hint) ? b.hint : []).slice(0, 6)
    .filter(h => h && RELS.includes(h.r) && /^[0-9]{3}$/.test(String(h.d || '')))
    .map(h => ({ r: h.r, d: String(h.d) }))
  const asks = [...new Set((Array.isArray(b.asks) ? b.asks : []).filter(x => REQ_TYPES.includes(x)))]
  return { v: 1, mode: b.mode, salt: b.salt, it, nonce: b.nonce, ct: b.ct, wraps, exp, hint, asks }
}

export default {
  async fetch(req, env) {
    const url = new URL(req.url)
    const p = url.pathname
    const now = Math.floor(Date.now() / 1000)
    let m

    // ── من البرنامج ──
    if (p === '/api/ping') {
      if (!authed(req, env)) return json({ error: 'unauthorized' }, 401)
      return json({ ok: true, version: VERSION, kv: !!env.CERTS })
    }
    if (p === '/api/stats' && req.method === 'GET') {
      if (!authed(req, env)) return json({ error: 'unauthorized' }, 401)
      const out = {}
      let cursor
      for (let i = 0; i < 10; i++) {
        const l = await env.CERTS.list({ prefix: 's:', cursor })
        for (const k of l.keys) { const v = await env.CERTS.get(k.name); if (v) out[k.name.slice(2)] = JSON.parse(v) }
        if (l.list_complete) break
        cursor = l.cursor
      }
      return json({ ok: true, stats: out })
    }
    if (p === '/api/reqs') {
      if (!authed(req, env)) return json({ error: 'unauthorized' }, 401)
      if (req.method === 'GET') {
        const out = []
        let cursor
        for (let i = 0; i < 10; i++) {
          const l = await env.CERTS.list({ prefix: 'q:', cursor })
          for (const k of l.keys) {
            const v = await env.CERTS.get(k.name)
            const [, kind, id] = k.name.split(':')
            if (v) out.push({ key: k.name, kind, id, ...JSON.parse(v) })
          }
          if (l.list_complete) break
          cursor = l.cursor
        }
        return json({ ok: true, reqs: out })
      }
      if (req.method === 'DELETE') {
        const b = await req.json().catch(() => ({}))
        const keys = (Array.isArray(b && b.keys) ? b.keys : []).filter(k => typeof k === 'string' && k.startsWith('q:')).slice(0, 500)
        for (const k of keys) await env.CERTS.delete(k)
        return json({ ok: true, deleted: keys.length })
      }
    }
    if (p === '/api/brand') {
      if (req.method === 'PUT') {
        if (!authed(req, env)) return json({ error: 'unauthorized' }, 401)
        const raw = await req.text()
        if (raw.length > MAX_BRAND) return json({ error: 'too big' }, 413)
        let b
        try { b = JSON.parse(raw) } catch (e) { return json({ error: 'bad body' }, 400) }
        if (!b || typeof b !== 'object' || Array.isArray(b)) return json({ error: 'bad body' }, 400)
        await env.CERTS.put('brand', JSON.stringify(b))
        return json({ ok: true })
      }
      return new Response(await env.CERTS.get('brand') || '{}', {
        headers: { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'public, max-age=300', 'X-Content-Type-Options': 'nosniff' } })
    }
    if ((m = p.match(/^\/api\/([a-z]+)\/([^/]+)$/)) && KINDS.includes(m[1])) {
      const K = m[1], id = m[2]
      if (!ID_RE.test(id)) return json({ error: 'bad id' }, 400)
      if (req.method === 'PUT') {
        if (!authed(req, env)) return json({ error: 'unauthorized' }, 401)
        const rec = cleanRecord(await req.json().catch(() => null), now)
        if (!rec) return json({ error: 'bad body' }, 400)
        await env.CERTS.put(K + ':' + id, JSON.stringify(rec), { expiration: rec.exp })
        await env.CERTS.delete('f:' + K + ':' + id)
        return json({ ok: true })
      }
      if (req.method === 'DELETE') {
        if (!authed(req, env)) return json({ error: 'unauthorized' }, 401)
        await env.CERTS.delete(K + ':' + id)
        await env.CERTS.delete('s:' + K + ':' + id)
        return json({ ok: true })
      }
    }

    // ── من موبايل الأهل ──
    if (p === '/icon.png') {
      const b = JSON.parse(await env.CERTS.get('brand') || '{}')
      const mm = String(b.logo || '').match(/^data:(image\/(?:png|jpeg|webp|gif));base64,([A-Za-z0-9+/=]+)$/)
      if (!mm) return new Response('', { status: 404 })
      const bin = Uint8Array.from(atob(mm[2]), c => c.charCodeAt(0))
      return new Response(bin, { headers: { 'Content-Type': mm[1], 'Cache-Control': 'public, max-age=86400', 'X-Content-Type-Options': 'nosniff' } })
    }
    if ((m = p.match(/^\/api\/([a-z]+)\/([^/]+)\/meta$/)) && KINDS.includes(m[1])) {
      if (!ID_RE.test(m[2])) return json({ error: 'bad id' }, 400)
      const raw = await env.CERTS.get(m[1] + ':' + m[2])
      if (!raw) return json({ error: 'gone' }, 404)
      const r = JSON.parse(raw)
      return json({ mode: r.mode, hint: r.hint || [], salt: r.salt, it: r.it })
    }
    if ((m = p.match(/^\/api\/([a-z]+)\/([^/]+)\/open$/)) && KINDS.includes(m[1]) && req.method === 'POST') {
      const K = m[1], id = m[2]
      if (!ID_RE.test(id)) return json({ error: 'bad id' }, 400)
      const fk = 'f:' + K + ':' + id
      const dk = 'd:' + K + ':' + id + ':' + new Date().toISOString().slice(0, 10)
      const fails = parseInt(await env.CERTS.get(fk) || '0', 10)
      const dayFails = parseInt(await env.CERTS.get(dk) || '0', 10)
      if (dayFails >= DAY_TRIES) return json({ error: 'locked', minutes: 0, day: 1 }, 429)
      if (fails >= MAX_TRIES) return json({ error: 'locked', minutes: Math.ceil(LOCK_SECONDS / 60) }, 429)
      const raw = await env.CERTS.get(K + ':' + id)
      if (!raw) return json({ error: 'gone' }, 404)
      const rec = JSON.parse(raw)
      const b = await req.json().catch(() => ({}))
      const check = b && typeof b.check === 'string' ? b.check : ''
      const wrap = /^[0-9a-f]{64}$/.test(check) ? rec.wraps.find(w => w.check === check) : null
      if (!wrap) {
        await env.CERTS.put(fk, String(fails + 1), { expirationTtl: LOCK_SECONDS })
        await env.CERTS.put(dk, String(dayFails + 1), { expirationTtl: 86400 * 2 })
        await stat(env, K, id, req, b, rec.exp, false)
        return json({ error: 'wrong', left: Math.max(0, MAX_TRIES - fails - 1) }, 401)
      }
      await env.CERTS.delete(fk)
      if (!b.again) await stat(env, K, id, req, b, rec.exp, true)
      return json({ ct: rec.ct, nonce: rec.nonce, w: wrap.w, exp: rec.exp })
    }
    if ((m = p.match(/^\/api\/(p|f)\/([^/]+)\/req$/)) && req.method === 'POST') {
      const K = m[1], id = m[2]
      if (!ID_RE.test(id)) return json({ error: 'bad id' }, 400)
      const fk = 'f:' + K + ':' + id
      const dk = 'd:' + K + ':' + id + ':' + new Date().toISOString().slice(0, 10)
      const fails = parseInt(await env.CERTS.get(fk) || '0', 10)
      const dayFails = parseInt(await env.CERTS.get(dk) || '0', 10)
      if (dayFails >= DAY_TRIES) return json({ error: 'locked', minutes: 0, day: 1 }, 429)
      if (fails >= MAX_TRIES) return json({ error: 'locked', minutes: Math.ceil(LOCK_SECONDS / 60) }, 429)
      const raw = await env.CERTS.get(K + ':' + id)
      if (!raw) return json({ error: 'gone' }, 404)
      const rec = JSON.parse(raw)
      const b = await req.json().catch(() => ({}))
      const check = b && typeof b.check === 'string' ? b.check : ''
      if (!(/^[0-9a-f]{64}$/.test(check) && rec.wraps.some(w => w.check === check))) {
        await env.CERTS.put(fk, String(fails + 1), { expirationTtl: LOCK_SECONDS })
        await env.CERTS.put(dk, String(dayFails + 1), { expirationTtl: 86400 * 2 })
        return json({ error: 'wrong' }, 401)
      }
      const t = b.t
      if (!REQ_TYPES.includes(t) || !(rec.asks || []).includes(t)) return json({ error: 'not offered' }, 400)
      const kid = typeof b.k === 'string' && /^[0-9a-f]{16}$/.test(b.k) ? b.k : ''
      if (K === 'f' && !kid) return json({ error: 'bad kid' }, 400)
      const l = await env.CERTS.list({ prefix: 'q:' + K + ':' + id + ':' })
      const waiting = []
      for (const k of l.keys) { const v = await env.CERTS.get(k.name); if (v) waiting.push(JSON.parse(v)) }
      if (waiting.some(x => x.t === t && (x.k || '') === kid)) return json({ ok: true, dup: 1 })
      if (waiting.length >= MAX_REQS) return json({ error: 'too_many' }, 429)
      const key = 'q:' + K + ':' + id + ':' + now.toString(36) + Math.random().toString(36).slice(2, 8)
      await env.CERTS.put(key, JSON.stringify({ t, k: kid, at: now }), { expirationTtl: REQ_TTL })
      return json({ ok: true })
    }
    if ((m = p.match(/^\/([a-z]+)\/([^/]+)$/)) && KINDS.includes(m[1]) && req.method === 'GET') {
      if (!ID_RE.test(m[2])) return html(PAGE_MSG('اللينك مش صحيح · This link is not valid'), 404)
      return html(VIEWER)
    }
    if (p === '/' || p === '') return html(VIEWER)
    return html(PAGE_MSG('الصفحة مش موجودة · Page not found'), 404)
  }
}

// عدادات الفتح لكل صفحة: العدد، والبلد والمدينة التقريبية (من Cloudflare)، والجهاز،
// واللغة، والقناة (?s=qr-cert / wa …)، وساعة اليوم. من غير IP ومن غير User-Agent كامل.
async function stat(env, K, id, req, b, exp, ok) {
  try {
    const sk = 's:' + K + ':' + id
    const s = JSON.parse(await env.CERTS.get(sk) || '{}')
    const now = new Date()
    const stamp = now.toISOString().slice(0, 16).replace('T', ' ')
    const inc = (f, k) => { if (!k) return; s[f] = s[f] || {}; s[f][k] = (s[f][k] || 0) + 1 }
    if (ok) {
      const cf = req.cf || {}
      const ua = req.headers.get('User-Agent') || ''
      s.n = (s.n || 0) + 1; s.first = s.first || stamp; s.last = stamp
      inc('cc', cf.country || '?')
      inc('ci', cf.city ? (cf.city + (cf.country ? ', ' + cf.country : '')) : '')
      inc('dv', /iPhone|iPad|iPod/i.test(ua) ? 'iphone' : /Android/i.test(ua) ? 'android' : /Mobile/i.test(ua) ? 'mobile' : 'computer')
      inc('lg', b && (b.lang === 'en' || b.lang === 'ar') ? b.lang : '')
      inc('ch', b && typeof b.s === 'string' && /^[a-z0-9-]{1,16}$/.test(b.s) ? b.s : 'direct')
      inc('hr', String(now.getUTCHours()))
    } else {
      s.bad = (s.bad || 0) + 1; s.bad_last = stamp
    }
    const ttl = Math.max(Math.floor(Date.now() / 1000) + 86400 * 30, (exp || 0) + 86400 * 400)
    await env.CERTS.put(sk, JSON.stringify(s), { expiration: ttl })
  } catch (e) { /* العدادات مش أهم من فتح الصفحة */ }
}

// ───────────────────────── التشفير في المتصفح ─────────────────────────
// الدالتين دول بيتحطّوا في الصفحة زي ما هما (toString)، وبيتجرّبوا في test/.

async function ppDerive(subtle, pageId, linkKeyHex, secret, saltB64, iterations) {
  const enc = new TextEncoder()
  const unb64 = s => Uint8Array.from(atob(s), c => c.charCodeAt(0))
  const fromHex = h => new Uint8Array(h.match(/../g).map(x => parseInt(x, 16)))
  const pw = await subtle.importKey('raw', enc.encode(secret), 'PBKDF2', false, ['deriveBits'])
  const stretched = new Uint8Array(await subtle.deriveBits(
    { name: 'PBKDF2', hash: 'SHA-512', salt: unb64(saltB64), iterations }, pw, 256))
  const link = fromHex(linkKeyHex)
  const ikm = new Uint8Array(link.length + stretched.length)
  ikm.set(link, 0); ikm.set(stretched, link.length)
  const base = await subtle.importKey('raw', ikm, 'HKDF', false, ['deriveBits'])
  const hk = async label => new Uint8Array(await subtle.deriveBits(
    { name: 'HKDF', hash: 'SHA-256', salt: enc.encode('pediapro-parents-v1'), info: enc.encode('pediapro-parents/' + label + '/' + pageId) }, base, 256))
  const wrapKey = await hk('wrap')
  const check = [...await hk('check')].map(x => x.toString(16).padStart(2, '0')).join('')
  return { wrapKey, check }
}

async function ppDecrypt(subtle, pageId, wrapKey, opened) {
  const unb64 = s => Uint8Array.from(atob(s), c => c.charCodeAt(0))
  const aad = new TextEncoder().encode(pageId)
  try {
    const w = unb64(opened.w)
    const kek = await subtle.importKey('raw', wrapKey, 'AES-GCM', false, ['decrypt'])
    const ck = await subtle.decrypt({ name: 'AES-GCM', iv: w.slice(0, 12), additionalData: aad }, kek, w.slice(12))
    const key = await subtle.importKey('raw', ck, 'AES-GCM', false, ['decrypt'])
    const plain = await subtle.decrypt({ name: 'AES-GCM', iv: unb64(opened.nonce), additionalData: aad }, key, unb64(opened.ct))
    return JSON.parse(new TextDecoder().decode(plain))
  } catch (e) {
    throw new Error('tamper')
  }
}

// ───────────────────────── الصفحة ─────────────────────────

const PAGE_MSG = t => `<!DOCTYPE html><html lang="ar" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>PediaPro</title><style>body{font-family:system-ui,Tahoma,sans-serif;background:#f1f5f9;display:flex;min-height:100vh;align-items:center;justify-content:center;margin:0;padding:16px}
div{background:#fff;padding:28px 30px;border-radius:16px;box-shadow:0 6px 24px rgba(0,0,0,.08);font-size:18px;font-weight:700;color:#0f2f45;text-align:center;line-height:1.8;max-width:420px}</style></head>
<body><div>${t}</div></body></html>`

function viewerMain() {
  const $ = s => document.getElementById(s)
  const T = {
    ar: {
      other: 'English', t_p: '🔒 ملف طفلك', t_f: '🔒 ملف أولادك', t_c: '🔒 شهادة التطعيمات', t_rx: '🔒 الروشتة', t_r: '🔒 التقرير الطبي',
      lead: 'اكتب تاريخ ميلاد الطفل وآخر ٤ أرقام من موبايل حد من أهله المسجّل في العيادة.',
      lead_f: 'اكتب تاريخ ميلاد أي طفل من أولادك وآخر ٤ أرقام من موبايل حد من الأهل المسجّل في العيادة.',
      lead_dob: 'اكتب تاريخ ميلاد الطفل.', lead_code: 'اكتب الكود (٦ أرقام) اللي وصلك في رسالة العيادة.',
      dob: 'تاريخ الميلاد', dd: 'اليوم', mm: 'الشهر', yy: 'السنة', p4: 'آخر ٤ أرقام من الموبايل', code: 'الكود',
      reg: 'الأرقام المسجّلة:', r_father: 'الأب', r_mother: 'الأم', r_guardian: 'ولي الأمر', r_self: 'رقم الطفل', r_other: 'رقم مسجّل',
      go: 'افتح', opening: 'بنفتح… ممكن ياخد ثانيتين', remember: 'افتكرني على الموبايل ده', forget: 'انسى الموبايل ده',
      safe: 'الصفحة متشفّرة ومحدش يقدر يقراها غير بالبيانات دي، ومتاحة لفترة محدودة. بنعدّ مرات الفتح والبلد بشكل تقريبي من غير أي بيانات شخصية.',
      pick: 'اختار اليوم والشهر والسنة.', need4: 'اكتب آخر ٤ أرقام.', need6: 'الكود ٦ أرقام.',
      bad: 'البيانات مش مطابقة.', left: n => 'فاضل ' + n + ' محاولات.', many: n => 'محاولات كتير. جرّب تاني بعد ' + n + ' دقيقة.', day: 'محاولات كتير النهارده. جرّب بكرة أو كلّم العيادة.',
      gone: 'الصفحة دي مش متاحة دلوقتي — مدتها خلصت أو اتقفلت. كلّم العيادة.', badlink: 'اللينك ناقص. افتحه تاني من الرسالة أو امسح الكود.',
      fail: 'ماتفتحتش. جرّب تاني.', tamper: 'الصفحة دي فيها مشكلة. كلّم العيادة.',
      updated: d => 'آخر تحديث ' + d, until: d => 'متاحة لحد ' + d, print: '⬇️ حفظ PDF / طباعة',
      home: 'افتح اللينك اللي وصلك من العيادة، أو امسح الكود (QR) المطبوع على الورقة.',
      ask_h: '📝 اطلب من العيادة', ask_sent: 'اتبعت ✅ — العيادة هتبلغك لما يجهز.', ask_dup: 'الطلب ده متبعت قبل كده ومستني.',
      ask_many: 'فيه طلبات كتير مستنية. كلّم العيادة.', ask_fail: 'ماتبعتش. جرّب تاني.', ask_again: 'افتح الصفحة تاني وجرّب.',
      st_new: 'مستني', st_done: 'جاهز ✅', st_pick: 'استلمه من العيادة',
      hours: '🗓️ مواعيد العيادة', call: 'اتصل', wa: 'واتساب العيادة', map: 'افتح الخريطة', loc: 'ar-EG-u-nu-latn',
      months: ['يناير', 'فبراير', 'مارس', 'أبريل', 'مايو', 'يونيو', 'يوليو', 'أغسطس', 'سبتمبر', 'أكتوبر', 'نوفمبر', 'ديسمبر']
    },
    en: {
      other: 'عربي', t_p: "🔒 Your child's record", t_f: "🔒 Your children's record", t_c: '🔒 Vaccination certificate', t_rx: '🔒 Prescription', t_r: '🔒 Medical report',
      lead: "Enter your child's date of birth and the last 4 digits of a family mobile number registered at the clinic.",
      lead_f: "Enter the date of birth of any of your children and the last 4 digits of a family mobile number registered at the clinic.",
      lead_dob: "Enter your child's date of birth.", lead_code: 'Enter the 6-digit code from the clinic\'s message.',
      dob: 'Date of birth', dd: 'Day', mm: 'Month', yy: 'Year', p4: 'Last 4 digits of the mobile', code: 'Code',
      reg: 'Registered numbers:', r_father: 'Father', r_mother: 'Mother', r_guardian: 'Guardian', r_self: "Child's own", r_other: 'Registered number',
      go: 'Open', opening: 'Opening… this may take a couple of seconds', remember: 'Remember me on this phone', forget: 'Forget this phone',
      safe: 'This page is encrypted and opens only with these details, for a limited time. We count openings and the approximate country, with no personal data.',
      pick: 'Choose the day, month and year.', need4: 'Enter the last 4 digits.', need6: 'The code is 6 digits.',
      bad: "The details don't match.", left: n => n + ' attempts left.', many: n => 'Too many attempts. Try again in ' + n + ' minutes.', day: 'Too many attempts today. Try tomorrow or call the clinic.',
      gone: 'This page is not available now — it expired or was closed. Please call the clinic.', badlink: 'This link is incomplete. Open it again from the message or scan the code.',
      fail: "It didn't open. Try again.", tamper: 'Something is wrong with this page. Please call the clinic.',
      updated: d => 'Last updated ' + d, until: d => 'Available until ' + d, print: '⬇️ Save PDF / Print',
      home: 'Open the link the clinic sent you, or scan the QR code printed on the paper.',
      ask_h: '📝 Ask the clinic', ask_sent: 'Sent ✅ — the clinic will let you know when it is ready.', ask_dup: 'This was already asked for and is waiting.',
      ask_many: 'Too many requests are waiting. Please call the clinic.', ask_fail: "It wasn't sent. Try again.", ask_again: 'Open the page again and retry.',
      st_new: 'Waiting', st_done: 'Ready ✅', st_pick: 'Collect it from the clinic',
      hours: '🗓️ Clinic hours', call: 'Call', wa: "Clinic's WhatsApp", map: 'Open map', loc: 'en-GB',
      months: ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']
    }
  }
  let L = 'ar'
  try { L = localStorage.getItem('pp_lang') || ((navigator.language || '').toLowerCase().startsWith('ar') ? 'ar' : 'en') } catch (e) {}
  if (!T[L]) L = 'ar'
  const t = k => T[L][k]
  const el = (tag, cls, txt) => { const e = document.createElement(tag); if (cls) e.className = cls; if (txt != null) e.textContent = txt; return e }
  const digits = s => String(s || '').replace(/[٠-٩]/g, d => '٠١٢٣٤٥٦٧٨٩'.indexOf(d)).replace(/[۰-۹]/g, d => '۰۱۲۳۴۵۶۷۸۹'.indexOf(d)).replace(/[^0-9]/g, '')
  const pick = (o, k) => (L === 'en' && o[k + '_en']) ? o[k + '_en'] : (o[k] || o[k + '_ar'] || '')

  const parts = location.pathname.split('/').filter(Boolean)
  const KIND = parts[0] || '', ID = parts[1] || ''
  const KEY = (location.hash || '').slice(1)
  const SRC = new URLSearchParams(location.search).get('s') || ''
  const SK = 'pp_s_' + KIND + ID
  let brand = {}, meta = null, payload = null, opened = null, lastMsg = null, CHECK = ''
  const asked = {}

  function applyLang() {
    document.documentElement.lang = L; document.documentElement.dir = L === 'ar' ? 'rtl' : 'ltr'
    $('lang').textContent = t('other')
    document.querySelectorAll('[data-t]').forEach(e => { e.textContent = t(e.dataset.t) })
    $('title').textContent = t('t_' + KIND) || ''
    $('lead').textContent = !meta ? '' : meta.mode === 'code' ? t('lead_code') : meta.mode === 'dob' ? t('lead_dob') : KIND === 'f' ? t('lead_f') : t('lead')
    $('d').options[0].text = t('dd'); $('mo').options[0].text = t('mm'); $('y').options[0].text = t('yy')
    T[L].months.forEach((m, i) => { const o = $('mo').options[i + 1]; if (o) o.text = (i + 1) + ' ' + m })
    renderHints(); renderBrand()
    if (lastMsg) say(lastMsg[0], lastMsg[1])
    if (payload) render()
  }
  function say(k, err, n) {
    lastMsg = [k, err]
    const v = T[L][k]
    $('msg').textContent = typeof v === 'function' ? v(n) : (v || '')
    $('msg').className = 'msg' + (err ? ' err' : '')
  }
  function renderHints() {
    const box = $('hints'); box.textContent = ''
    if (!meta || meta.mode !== 'dob_phone' || !meta.hint || !meta.hint.length) { box.hidden = true; return }
    box.hidden = false
    box.appendChild(el('span', 'hl', t('reg')))
    const firsts = meta.hint.map(h => h.d)
    meta.hint.forEach(h => {
      const same = firsts.filter(x => x === h.d).length > 1
      const s = el('span', 'hn')
      s.appendChild(el('b', '', t('r_' + h.r) || t('r_other')))
      if (!same) { const n = el('span', 'num', h.d + '••••••••'); n.dir = 'ltr'; s.appendChild(n) }
      box.appendChild(s)
    })
  }
  function renderBrand() {
    const b = brand || {}
    $('cn').textContent = pick(b, 'name') || ''
    $('tag').textContent = pick(b, 'tagline') || ''
    if (/^data:image\/(png|jpeg|webp|gif);base64,/.test(b.logo || '')) { $('logo').src = b.logo; $('logo').hidden = false }
    if (b.color && /^#[0-9a-fA-F]{6}$/.test(b.color)) document.documentElement.style.setProperty('--brand', b.color)
    const hrs = $('hrs'); hrs.textContent = ''
    const list = Array.isArray(L === 'en' && b.hours_en ? b.hours_en : b.hours) ? (L === 'en' && b.hours_en ? b.hours_en : b.hours) : []
    list.slice(0, 14).forEach(h => hrs.appendChild(el('li', '', String(h))))
    const acts = $('acts'); acts.textContent = ''
    ;(Array.isArray(b.phones) ? b.phones : []).slice(0, 4).forEach(ph => {
      const n = digits(ph); if (n.length < 6) return
      const a = el('a', 'call'); a.href = 'tel:' + n
      a.appendChild(el('small', '', t('call'))); const nb = el('b', '', n); nb.dir = 'ltr'; a.appendChild(nb); acts.appendChild(a)
    })
    const wa = digits(b.whatsapp)
    if (wa.length >= 8) { const a = el('a', 'wa', t('wa')); a.href = 'https://wa.me/' + wa; a.target = '_blank'; a.rel = 'noopener'; acts.appendChild(a) }
    const addr = pick(b, 'address'); $('addr').textContent = addr ? '📍 ' + addr + ' ' : ''
    if (addr && /^https:\/\//.test(b.map || '')) { const a = el('a', '', t('map')); a.href = b.map; a.target = '_blank'; a.rel = 'noopener'; $('addr').appendChild(a) }
    const ann = pick(b, 'announce'); $('ann').textContent = ann; $('ann').hidden = !ann
    $('ad').hidden = !(list.length || acts.childNodes.length || addr || ann)
    document.title = (t('t_' + KIND) || '').replace('🔒 ', '') + (pick(b, 'name') ? ' | ' + pick(b, 'name') : '')
  }
  function render() {
    const v = $('view'); v.textContent = ''
    const info = el('div', 'bar')
    const who = el('div', 'meta'); who.appendChild(el('b', '', payload.name || ''))
    if (payload.updated) { who.appendChild(el('br')); who.appendChild(document.createTextNode(T[L].updated(payload.updated))) }
    if (opened && opened.exp) { who.appendChild(el('br')); who.appendChild(document.createTextNode(T[L].until(new Date(opened.exp * 1000 - 864e5).toLocaleDateString(t('loc'))))) }
    let rm = false; try { rm = !!localStorage.getItem(SK) } catch (e) {}
    if (rm) { const f = el('button', 'lnk', t('forget')); f.onclick = () => { try { localStorage.removeItem(SK) } catch (e) {}; f.remove() }; who.appendChild(el('br')); who.appendChild(f) }
    info.appendChild(who)
    const pr = el('button', 'btn small', t('print')); pr.onclick = () => print(); info.appendChild(pr)
    v.appendChild(info)
    const kids = Array.isArray(payload.kids) ? payload.kids : [payload]
    kids.forEach((k, i) => {
      const box = kids.length > 1 ? el('details', 'kid') : el('div', 'kid')
      if (kids.length > 1) { const s = el('summary', '', k.name || ''); box.appendChild(s); if (i === 0) box.open = true }
      ;(Array.isArray(k.cards) ? k.cards : []).length && box.appendChild(cards(k.cards))
      ;(Array.isArray(k.sections) ? k.sections : []).forEach(sec => box.appendChild(section(sec)))
      // A report as the clinic's own page (أ-٣ب: assessments, lab results):
      // in a sandboxed frame — its own opaque origin, no reach into this page.
      if (typeof k.doc === 'string' && k.doc) {
        const f = el('iframe', 'doc'); f.setAttribute('sandbox', 'allow-scripts allow-modals')
        f.setAttribute('title', k.name || ''); f.srcdoc = (L === 'en' && typeof k.doc_en === 'string' && k.doc_en) ? k.doc_en : k.doc
        box.appendChild(f)
      }
      if (Array.isArray(payload.asks) && payload.asks.length && (KIND === 'p' || KIND === 'f')) box.appendChild(asks(k))
      v.appendChild(box)
    })
    v.hidden = false
  }
  // «اطلب من العيادة» (أ-٥): اللي الطفل طلبه وحالته، وزرار لكل نوع العيادة فاتحاه.
  function asks(k) {
    const s = el('section', 'sec asks')
    s.appendChild(el('h2', '', t('ask_h')))
    const label = a => pick(a, 'label')
    const byT = {}; payload.asks.forEach(a => { byT[a.t] = a })
    const mine = (Array.isArray(k.reqs) ? k.reqs : []).filter(r => byT[r.t] || r.state === 'done')
    if (mine.length) {
      const tb = el('table'); const body = el('tbody')
      mine.slice(0, 12).forEach(r => {
        const tr = el('tr')
        tr.appendChild(el('td', '', label(byT[r.t] || r)))
        tr.appendChild(el('td', '', String(r.at || '')))
        const st = el('td'); st.appendChild(el('b', '', t(r.state === 'done' ? 'st_done' : 'st_new')))
        if (r.state === 'done') st.appendChild(el('small', 'note', ' ' + t('st_pick')))
        tr.appendChild(st); body.appendChild(tr)
      })
      tb.appendChild(body); s.appendChild(tb)
    }
    const waiting = new Set(mine.filter(r => r.state !== 'done').map(r => r.t))
    const row = el('div', 'askrow')
    const msg = el('p', 'note askmsg')
    const notes = el('ul', 'asknotes')
    payload.asks.forEach(a => {
      const b = el('button', 'btn small ghost', label(a))
      const id = (k.k || '') + a.t
      if (waiting.has(a.t) || asked[id]) b.disabled = true
      b.onclick = async () => {
        b.disabled = true; msg.textContent = ''
        try {
          const r = await fetch('/api/' + KIND + '/' + ID + '/req', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ check: CHECK, t: a.t, k: k.k || '' }) })
          const j = await r.json().catch(() => ({}))
          if (r.ok) { asked[id] = 1; msg.textContent = t(j.dup ? 'ask_dup' : 'ask_sent'); return }
          msg.textContent = t(r.status === 429 && j.error === 'too_many' ? 'ask_many' : r.status === 401 || r.status === 404 ? 'ask_again' : 'ask_fail')
          if (r.status !== 429) b.disabled = false
        } catch (e) { msg.textContent = t('ask_fail'); b.disabled = false }
      }
      row.appendChild(b)
      const n = pick(a, 'note'); if (n) notes.appendChild(el('li', '', n))
    })
    // The buttons in one even grid, the price notes together under them — so
    // nothing sits between two buttons.
    s.appendChild(row); s.appendChild(msg); if (notes.children.length) s.appendChild(notes)
    return s
  }
  function cards(list) {
    const g = el('div', 'cards')
    list.slice(0, 12).forEach(c => { const d = el('div', 'stat'); d.appendChild(el('small', '', pick(c, 'label'))); d.appendChild(el('b', '', pick(c, 'value'))); g.appendChild(d) })
    return g
  }
  function section(sec) {
    const s = el('section', 'sec')
    s.appendChild(el('h2', '', pick(sec, 'title')))
    const rows = Array.isArray(L === 'en' && sec.rows_en ? sec.rows_en : sec.rows) ? (L === 'en' && sec.rows_en ? sec.rows_en : sec.rows) : []
    if (rows.length) {
      const tb = el('table'); const body = el('tbody')
      rows.slice(0, 400).forEach(r => { const tr = el('tr'); (Array.isArray(r) ? r : [r]).slice(0, 6).forEach(c => tr.appendChild(el('td', '', String(c == null ? '' : c)))); body.appendChild(tr) })
      tb.appendChild(body); s.appendChild(tb)
    }
    const note = pick(sec, 'note'); if (note) s.appendChild(el('p', 'note', note))
    return s
  }
  function show(j, o) {
    opened = j; payload = o
    document.body.classList.add('opened'); $('ask').hidden = true
    render(); scrollTo(0, 0)
  }
  async function doOpen(secret, auto) {
    $('go').disabled = true; say('opening')
    try {
      const subtle = crypto.subtle
      const d = await ppDerive(subtle, ID, KEY, secret, meta.salt, meta.it)
      const r = await fetch('/api/' + KIND + '/' + ID + '/open', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ check: d.check, lang: L, s: SRC, again: auto ? 1 : 0 }) })
      const j = await r.json().catch(() => ({}))
      if (r.status === 401) {
        if (auto) { try { localStorage.removeItem(SK) } catch (e) {}; $('msg').textContent = ''; lastMsg = null }
        else { lastMsg = null; $('msg').textContent = t('bad') + ' ' + T[L].left(j.left == null ? '' : j.left); $('msg').className = 'msg err' }
        $('go').disabled = false; return
      }
      if (r.status === 429) { if (j.day) say('day', true); else say('many', true, j.minutes || 15); $('go').disabled = false; return }
      if (r.status === 404) { say('gone', true); return }
      if (!r.ok) { say('fail', true); $('go').disabled = false; return }
      let o
      try { o = await ppDecrypt(subtle, ID, d.wrapKey, j) } catch (e) { say('tamper', true); return }
      try { if ($('remember').checked) localStorage.setItem(SK, secret); else localStorage.removeItem(SK) } catch (e) {}
      CHECK = d.check
      show(j, o)
    } catch (e) { say('fail', true); $('go').disabled = false }
  }

  $('lang').onclick = () => { L = L === 'ar' ? 'en' : 'ar'; try { localStorage.setItem('pp_lang', L) } catch (e) {}; applyLang() }
  for (let i = 1; i <= 31; i++) $('d').add(new Option(String(i), String(i).padStart(2, '0')))
  for (let i = 1; i <= 12; i++) $('mo').add(new Option(String(i), String(i).padStart(2, '0')))
  const Y = new Date().getFullYear(); for (let y = Y; y >= Y - 25; y--) $('y').add(new Option(String(y), String(y)))
  fetch('/api/brand').then(r => r.json()).then(b => { brand = b || {}; renderBrand() }).catch(() => {})

  if (!['p', 'f', 'c', 'rx', 'r'].includes(KIND)) { $('ask').hidden = true; $('home').hidden = false; applyLang(); return }
  applyLang()
  if (!/^[0-9a-f]{32}$/.test(KEY)) { say('badlink', true); $('go').disabled = true; return }
  $('go').disabled = true
  let saved = ''; try { saved = localStorage.getItem(SK) || '' } catch (e) {}
  if (saved) $('remember').checked = true
  fetch('/api/' + KIND + '/' + ID + '/meta').then(r => r.status === 404 ? { gone: 1 } : r.json()).then(x => {
    if (x.gone) { say('gone', true); try { localStorage.removeItem(SK) } catch (e) {}; return }
    meta = x
    $('phw').hidden = x.mode !== 'dob_phone'; $('cdw').hidden = x.mode !== 'code'; $('dobw').hidden = x.mode === 'code'
    $('go').disabled = false; applyLang()
    if (saved) doOpen(saved, true)
  }).catch(() => say('fail', true))
  $('go').onclick = () => {
    if (!meta) return
    if (meta.mode === 'code') { const c = digits($('cd').value); if (c.length !== 6) { say('need6', true); return } doOpen('code:' + c, false); return }
    const dob = $('y').value && $('mo').value && $('d').value ? $('y').value + '-' + $('mo').value + '-' + $('d').value : ''
    if (!dob) { say('pick', true); return }
    if (meta.mode === 'dob') { doOpen(dob, false); return }
    const p4 = digits($('p4').value)
    if (p4.length !== 4) { say('need4', true); return }
    doOpen(dob + '|' + p4, false)
  }
}

export const VIEWER = `<!DOCTYPE html><html lang="ar" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="theme-color" content="#0f4c6b">
<meta name="robots" content="noindex,nofollow">
<link rel="icon" href="/icon.png"><link rel="apple-touch-icon" href="/icon.png">
<title>PediaPro</title>
<style>
:root{--brand:#0f6b8f;--ink:#0f2f45;--muted:#5b6b7a;--line:#e2edf3;--bg:#f3f7f9}
*{box-sizing:border-box}html{-webkit-text-size-adjust:100%}
body{margin:0;font-family:system-ui,'Segoe UI',Tahoma,sans-serif;background:var(--bg);color:var(--ink);line-height:1.6}
.hero{background:linear-gradient(150deg,var(--ink) 0%,var(--brand) 100%);color:#fff;padding:18px 16px 64px;text-align:center;position:relative;overflow:hidden}
.hero:after{content:"";position:absolute;inset:auto -10% -36px -10%;height:72px;background:var(--bg);border-radius:50% 50% 0 0}
#logo{width:72px;height:72px;object-fit:contain;border-radius:18px;background:#fff;padding:6px;box-shadow:0 4px 14px rgba(0,0,0,.2)}
.hero h1{position:relative;margin:8px 0 0;font-size:20px;font-weight:800}
#tag{position:relative;margin:2px 0 0;font-size:13px;opacity:.85}
#lang{position:absolute;top:14px;inset-inline-end:14px;z-index:3;font:700 13px system-ui,sans-serif;color:#fff;background:rgba(255,255,255,.14);border:1px solid rgba(255,255,255,.35);border-radius:20px;padding:4px 14px;cursor:pointer}
main{padding:0 16px}
.card{position:relative;z-index:2;max-width:460px;margin:-40px auto 14px;background:#fff;border-radius:18px;box-shadow:0 10px 30px rgba(15,47,69,.12);padding:20px}
.card h2{font-size:17px;margin:0 0 4px}
.lead{color:var(--muted);font-size:13.5px;margin:0 0 12px}
label{display:block;font-weight:700;font-size:13px;margin:10px 0 6px}
.row{display:grid;grid-template-columns:1fr 1.5fr 1.2fr;gap:8px}
select,input{font:inherit;font-size:16px;color:var(--ink);background:#fff;border:1.5px solid #c7dde8;border-radius:11px;padding:10px 6px;width:100%;min-width:0}
#p4,#cd{font-size:22px;letter-spacing:.4em;text-align:center;direction:ltr;font-weight:700}
:focus-visible{outline:3px solid #38bdf8;outline-offset:2px}
#hints{margin-top:8px;font-size:12.5px;color:var(--muted);display:flex;flex-wrap:wrap;gap:6px 12px}
#hints .hl{width:100%}#hints .hn b{margin-inline-end:4px;color:var(--ink)}#hints .num{unicode-bidi:isolate}
.btn{font:inherit;font-weight:700;font-size:16px;border:0;border-radius:12px;padding:12px 16px;cursor:pointer;width:100%;margin-top:14px;background:var(--brand);color:#fff}
.btn:disabled{opacity:.6}.btn.small{width:auto;margin:0;padding:8px 14px;font-size:14px}
.msg{margin-top:10px;font-size:14px;min-height:20px}.msg.err{color:#b91c1c}
.rem{display:flex;align-items:center;gap:8px;margin-top:12px;font-size:13px;font-weight:400;cursor:pointer}.rem input{width:18px;height:18px}
.safe{max-width:460px;margin:0 auto 12px;font-size:12px;color:var(--muted);padding:0 4px}
#home .card{text-align:center}
#view{max-width:880px;margin:-40px auto 14px;position:relative;z-index:2}
.bar{background:#fff;border-radius:14px;box-shadow:0 6px 20px rgba(15,47,69,.1);padding:10px 12px;margin-bottom:10px;display:flex;gap:10px;flex-wrap:wrap;align-items:center}
.bar .meta{flex:1;font-size:13px;color:var(--muted);min-width:0}.bar .meta b{color:var(--ink);font-size:15px}
.lnk{background:none;border:0;color:var(--muted);font:inherit;font-size:12px;text-decoration:underline;cursor:pointer;padding:0}
.kid{display:block;margin-bottom:12px}details.kid>summary{background:#fff;border-radius:12px;padding:10px 14px;font-weight:800;cursor:pointer;box-shadow:0 2px 8px rgba(15,47,69,.06)}
.doc{display:block;width:100%;height:80vh;border:1px solid #d8dde2;border-radius:12px;background:#fff;margin:8px 0}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:8px;margin:8px 0}
.stat{background:#fff;border:1px solid var(--line);border-radius:12px;padding:10px 12px}.stat small{display:block;color:var(--muted);font-size:12px}.stat b{font-size:18px}
.sec{background:#fff;border-radius:14px;box-shadow:0 2px 10px rgba(15,47,69,.06);padding:12px 14px;margin:10px 0;overflow-x:auto}
.sec h2{font-size:16px;margin:0 0 8px}
.sec table{width:100%;border-collapse:collapse;font-size:14px}.sec td{border-top:1px solid var(--line);padding:7px 6px;vertical-align:top}
.sec .note{color:var(--muted);font-size:12.5px;margin:8px 0 0}
.askrow{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:10px;margin-top:10px}.askrow .btn.small{width:100%;padding:11px 12px}.askmsg:empty{display:none}.asknotes{margin:10px 0 0;padding:0;list-style:none;color:var(--muted,#64748b);font-size:13px;line-height:1.7}.asknotes li{padding-inline-start:14px;position:relative}.asknotes li:before{content:'•';position:absolute;inset-inline-start:0}
.btn.ghost{background:#fff;color:var(--brand);border:1.5px solid var(--brand)}.btn.ghost:disabled{opacity:.45}
#ad{max-width:460px;margin:14px auto;background:#fff;border:1.5px solid var(--line);border-radius:18px;padding:16px}
#ad h2{margin:0 0 8px;font-size:16px}#hrs{list-style:none;margin:0;padding:0}#hrs li{border:1px solid var(--line);border-radius:10px;padding:6px 10px;margin-bottom:6px;font-size:14px}
#ann{background:#fff7ed;border:1px solid #fed7aa;color:#9a3412;border-radius:12px;padding:10px 12px;font-size:14px;margin:8px 0;white-space:pre-line}
#acts{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-top:10px}
#acts a{display:flex;flex-direction:column;text-decoration:none;border:1.5px solid var(--line);border-radius:12px;padding:8px 10px;color:var(--ink)}
#acts a small{color:var(--muted);font-size:11px}#acts .wa{grid-column:1/-1;background:#16a34a;color:#fff;border:0;text-align:center;font-weight:700}
#addr{font-size:12.5px;color:#475569;margin:10px 0 0}#addr a{color:var(--brand);font-weight:700}
footer{text-align:center;font-size:11px;color:#94a3b8;padding:14px 12px 26px}
@media print{.hero,#lang,.bar .btn,.lnk,#ad,.safe,footer,.asks{display:none}#view{margin:0}body{background:#fff}}
</style></head><body>
<header class="hero">
  <button id="lang" type="button">English</button>
  <img id="logo" alt="" hidden>
  <h1 id="cn"></h1><p id="tag"></p>
</header>
<main>
<section id="ask">
 <div class="card">
  <h2 id="title"></h2>
  <p class="lead" id="lead"></p>
  <div id="dobw"><label for="d" data-t="dob"></label>
  <div class="row"><select id="d"><option value=""></option></select><select id="mo"><option value=""></option></select><select id="y"><option value=""></option></select></div></div>
  <div id="phw" hidden><label for="p4" data-t="p4"></label><input id="p4" inputmode="numeric" autocomplete="off" maxlength="4" placeholder="----"><div id="hints" hidden></div></div>
  <div id="cdw" hidden><label for="cd" data-t="code"></label><input id="cd" inputmode="numeric" autocomplete="one-time-code" maxlength="6" placeholder="------"></div>
  <label class="rem"><input type="checkbox" id="remember"><span data-t="remember"></span></label>
  <button class="btn" id="go" type="button" data-t="go"></button>
  <div class="msg" id="msg" role="status"></div>
 </div>
 <p class="safe" data-t="safe"></p>
</section>
<section id="home" hidden><div class="card"><p data-t="home"></p></div></section>
<section id="view" hidden></section>
<section id="ad" hidden><h2 data-t="hours"></h2><div id="ann" hidden></div><ul id="hrs"></ul><div id="acts"></div><p id="addr"></p></section>
</main>
<footer>PediaPro</footer>
<script>
${ppDerive.toString()}
${ppDecrypt.toString()}
(${viewerMain.toString()})()
</script></body></html>
`
