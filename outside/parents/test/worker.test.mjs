// The Worker against a fake KV: run with `node outside/parents/test/worker.test.mjs`.
// The program's test suite runs this (tests/test_the_parents_page_outside.py) and
// passes PP_FIXTURE: a page sealed by app/utils/parents_crypto.py, so what Python
// seals is opened here with the very functions the page uses.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import vm from 'node:vm'
import worker, { VIEWER, VERSION, cleanRecord } from '../worker.js'

// ------------------------------------------------------------ fake KV
class KV {
  constructor() { this.m = new Map() }
  async get(k) { const v = this.m.get(k); return v === undefined ? null : v.v }
  async put(k, v, o = {}) { this.m.set(k, { v: String(v), o }) }
  async delete(k) { this.m.delete(k) }
  async list({ prefix = '' } = {}) { return { keys: [...this.m.keys()].filter(k => k.startsWith(prefix)).map(name => ({ name })), list_complete: true } }
}
const TOKEN = 'u'.repeat(40)
const env = { CERTS: new KV(), UPLOAD_TOKEN: TOKEN }
const call = (method, path, body, auth) => worker.fetch(new Request('https://pp.example.workers.dev' + path, {
  method, headers: { 'Content-Type': 'application/json', ...(auth ? { Authorization: 'Bearer ' + TOKEN } : {}), 'User-Agent': 'Mozilla/5.0 (Linux; Android 14)' },
  body: body === undefined ? undefined : JSON.stringify(body) }), env)

// The page's own two functions, taken out of the page itself.
const script = VIEWER.split('<script>')[1].split('</script>')[0]
new vm.Script(script) // the page's script parses (the reference once broke on an apostrophe)
// wrangler's bundle puts __name(...) inside the functions the page carries;
// the page defines it first, or nothing on the page gets its words.
assert.ok(/^\s*(\/\/[^\n]*\n\s*)*var __name = function \(fn\) \{ return fn \}\n/.test(script))
const ctx = { atob, TextEncoder, TextDecoder, Uint8Array, JSON, Error }
vm.createContext(ctx)
vm.runInContext(script.split('\n(function viewerMain')[0], ctx)
const { ppDerive, ppDecrypt } = ctx
const subtle = globalThis.crypto.subtle

let passed = 0
const test = async (name, fn) => { await fn(); passed++; console.log('ok -', name) }

await test('ping needs the key, and says the version', async () => {
  assert.equal((await call('GET', '/api/ping')).status, 401)
  const r = await call('GET', '/api/ping', undefined, true)
  assert.equal(r.status, 200)
  assert.deepEqual(await r.json(), { ok: true, version: VERSION, kv: true })
})

await test('a short UPLOAD_TOKEN never authorises', async () => {
  const weak = { CERTS: new KV(), UPLOAD_TOKEN: 'short' }
  const r = await worker.fetch(new Request('https://x/api/ping', { headers: { Authorization: 'Bearer short' } }), weak)
  assert.equal(r.status, 401)
})

const now = Math.floor(Date.now() / 1000)
const good = {
  v: 1, mode: 'dob_phone', salt: Buffer.alloc(16, 1).toString('base64'), it: 210000,
  nonce: Buffer.alloc(12, 2).toString('base64'), ct: Buffer.alloc(40, 3).toString('base64'),
  wraps: [{ check: 'a'.repeat(64), w: Buffer.alloc(60, 4).toString('base64') }], exp: now + 86400,
  hint: [{ r: 'mother', d: '012' }, { r: 'x', d: '010' }, { r: 'father', d: '0101' }]
}

await test('what is uploaded is checked: weak rounds, no wraps, plain fields all refused', async () => {
  assert.ok(cleanRecord(good, now))
  for (const bad of [{ it: 1000 }, { wraps: [] }, { v: 2 }, { mode: 'x' }, { exp: now + 10 }, { salt: 'AA==' },
    { wraps: [{ check: 'zz', w: good.wraps[0].w }] }]) {
    assert.equal(cleanRecord({ ...good, ...bad }, now), null, JSON.stringify(bad))
  }
  // Anything else the program might send is dropped, never stored.
  const kept = cleanRecord({ ...good, name: 'Ahmed', phone: '01012345678' }, now)
  assert.equal(kept.name, undefined); assert.equal(kept.phone, undefined)
  // Only a known relation and exactly three digits make a hint.
  assert.deepEqual(kept.hint, [{ r: 'mother', d: '012' }])
})

await test('upload needs the key; meta shows the mode, the hints and the salt only', async () => {
  assert.equal((await call('PUT', '/api/p/abcdefgh12', good)).status, 401)
  assert.equal((await call('PUT', '/api/p/abcdefgh12', good, true)).status, 200)
  const meta = await (await call('GET', '/api/p/abcdefgh12/meta')).json()
  assert.deepEqual(Object.keys(meta).sort(), ['hint', 'it', 'mode', 'salt'])
  assert.equal((await call('GET', '/api/p/nothere123/meta')).status, 404)
  assert.equal((await call('GET', '/api/zz/abcdefgh12/meta')).status, 404)
})

await test('five wrong tries lock the page for a quarter of an hour', async () => {
  for (let i = 0; i < 5; i++) {
    const r = await call('POST', '/api/p/abcdefgh12/open', { check: 'b'.repeat(64) })
    assert.equal(r.status, 401)
    assert.equal((await r.json()).left, 4 - i)
  }
  const r = await call('POST', '/api/p/abcdefgh12/open', { check: 'a'.repeat(64) })
  assert.equal(r.status, 429)
  assert.equal((await r.json()).minutes, 15)
  const st = JSON.parse(await env.CERTS.get('s:p:abcdefgh12'))
  assert.equal(st.bad, 5)
})

await test('twenty wrong tries in a day lock it for the day', async () => {
  const K = new KV(); const e2 = { CERTS: K, UPLOAD_TOKEN: TOKEN }
  await worker.fetch(new Request('https://x/api/p/daylock123', { method: 'PUT', headers: { Authorization: 'Bearer ' + TOKEN }, body: JSON.stringify(good) }), e2)
  for (let i = 0; i < 20; i++) { await K.delete('f:p:daylock123'); await worker.fetch(new Request('https://x/api/p/daylock123/open', { method: 'POST', body: JSON.stringify({ check: 'c'.repeat(64) }) }), e2) }
  await K.delete('f:p:daylock123')
  const r = await worker.fetch(new Request('https://x/api/p/daylock123/open', { method: 'POST', body: JSON.stringify({ check: 'a'.repeat(64) }) }), e2)
  assert.equal(r.status, 429); assert.equal((await r.json()).day, 1)
})

await test('the page and the not-found page', async () => {
  const r = await call('GET', '/p/abcdefgh12')
  assert.equal(r.status, 200)
  assert.match(r.headers.get('Content-Security-Policy'), /frame-ancestors 'none'/)
  assert.equal(r.headers.get('Cache-Control'), 'no-store')
  const body = await r.text()
  assert.ok(!/cdn|googleapis|sha3/i.test(body), 'no outside library or font')
  assert.equal((await call('GET', '/p/bad')).status, 404)
  assert.equal((await call('GET', '/nope')).status, 404)
})

await test('brand: only the program sets it, everyone reads it', async () => {
  assert.equal((await call('PUT', '/api/brand', { name: 'x' })).status, 401)
  assert.equal((await call('PUT', '/api/brand', { name: 'عيادة', logo: 'data:image/png;base64,iVBORw0KGgo=' }, true)).status, 200)
  assert.equal((await (await call('GET', '/api/brand')).json()).name, 'عيادة')
  assert.equal((await call('GET', '/icon.png')).headers.get('Content-Type'), 'image/png')
})

const fx = process.env.PP_FIXTURE ? JSON.parse(readFileSync(process.env.PP_FIXTURE, 'utf8')) : null
if (fx) {
  await test('a page sealed by the program opens here, with each registered number', async () => {
    assert.equal((await call('PUT', '/api/p/' + fx.id, fx.record, true)).status, 200)
    const meta = await (await call('GET', '/api/p/' + fx.id + '/meta')).json()
    for (const secret of fx.secrets) {
      const d = await ppDerive(subtle, fx.id, fx.key, secret, meta.salt, meta.it)
      assert.equal(d.check.length, 64)
      const r = await call('POST', '/api/p/' + fx.id + '/open?x=1', { check: d.check, s: 'qr-cert', lang: 'ar' })
      assert.equal(r.status, 200)
      const opened = await r.json()
      assert.deepEqual(await ppDecrypt(subtle, fx.id, d.wrapKey, opened), fx.payload)
    }
    const st = JSON.parse(await env.CERTS.get('s:p:' + fx.id))
    assert.equal(st.n, fx.secrets.length); assert.equal(st.ch['qr-cert'], fx.secrets.length); assert.equal(st.dv.android, fx.secrets.length)
  })
  await test('a wrong secret gives a check the Worker does not know', async () => {
    const meta = await (await call('GET', '/api/p/' + fx.id + '/meta')).json()
    const d = await ppDerive(subtle, fx.id, fx.key, fx.wrong, meta.salt, meta.it)
    assert.equal((await call('POST', '/api/p/' + fx.id + '/open', { check: d.check })).status, 401)
  })
  await test('the same secret with another link key does not open either', async () => {
    const meta = await (await call('GET', '/api/p/' + fx.id + '/meta')).json()
    const d = await ppDerive(subtle, fx.id, 'f'.repeat(32), fx.secrets[0], meta.salt, meta.it)
    assert.equal((await call('POST', '/api/p/' + fx.id + '/open', { check: d.check })).status, 401)
  })
  await test('one changed byte and the page says it was tampered with', async () => {
    const meta = await (await call('GET', '/api/p/' + fx.id + '/meta')).json()
    const d = await ppDerive(subtle, fx.id, fx.key, fx.secrets[0], meta.salt, meta.it)
    const opened = await (await call('POST', '/api/p/' + fx.id + '/open', { check: d.check })).json()
    const ct = Buffer.from(opened.ct, 'base64'); ct[3] ^= 1
    await assert.rejects(ppDecrypt(subtle, fx.id, d.wrapKey, { ...opened, ct: ct.toString('base64') }), /tamper/)
    await assert.rejects(ppDecrypt(subtle, 'otherid123', d.wrapKey, opened), /tamper/)
  })
  await test('closing a page removes it and its counters', async () => {
    assert.equal((await call('DELETE', '/api/p/' + fx.id, undefined, true)).status, 200)
    assert.equal((await call('GET', '/api/p/' + fx.id + '/meta')).status, 404)
    assert.equal(await env.CERTS.get('s:p:' + fx.id), null)
  })
}

// ------------------------------------------------- the visit's survey (أ-٦)
await test('the rate page is the survey page, put in by build-rate.mjs', async () => {
  const { inParents } = await import('../../site/build-rate.mjs')
  const src = readFileSync(new URL('../worker.js', import.meta.url), 'utf8')
  assert.equal(src, inParents(src), 'worker.js has an old rate page: run node outside/site/build-rate.mjs')
  assert.ok(!/^import /m.test(src), 'worker.js stays one file the IT can paste')
  const r = await call('GET', '/rate/?t=abcdefgh12')
  assert.equal(r.status, 200)
  const page = await r.text()
  assert.ok(page.includes("fetch('/api/survey"))
  assert.ok((r.headers.get('Content-Security-Policy') || '').includes("connect-src 'self'"))
})
await test('a survey goes up, is answered once, pulled and deleted', async () => {
  const S = 'svTok' + 'x'.repeat(20)
  const cfg = { steps: [{ key: 'doctor', kind: 'stars', builtin: true, label: 'الطبيب' }], labels: {} }
  assert.equal((await call('POST', '/api/survey/sync', { action: 'push', surveys: [{ token: S, config: cfg, days: 30 }] })).status, 401)
  const up = await (await call('POST', '/api/survey/sync', { action: 'push', brand: { name: 'عيادة' },
    surveys: [{ token: S, config: cfg, days: 30 }, { token: 'bad token', config: cfg }] }, true)).json()
  assert.deepEqual(up, { ok: true, pushed: [S] })
  const got = await (await call('GET', '/api/survey?t=' + S)).json()
  assert.equal(got.ok, true); assert.equal(got.done, false); assert.equal(got.brand.name, 'عيادة')
  assert.equal(got.survey.steps[0].key, 'doctor')
  assert.equal((await call('GET', '/api/survey?t=' + 'n'.repeat(20))).status, 404)
  const a = await call('POST', '/api/survey', { t: S, answers: { doctor_rating: 5, comment: 'كويس', evil: 'x', concern: ['doctor:wait'] } })
  assert.deepEqual(await a.json(), { ok: true })
  const again = await call('POST', '/api/survey', { t: S, answers: { doctor_rating: 1 } })
  assert.deepEqual(await again.json(), { ok: true, already: true })
  assert.equal((await (await call('GET', '/api/survey?t=' + S)).json()).done, true)
  assert.equal((await call('POST', '/api/survey/sync', { action: 'pull' })).status, 401)
  const pulled = await (await call('POST', '/api/survey/sync', { action: 'pull' }, true)).json()
  assert.equal(pulled.answers.length, 1)
  assert.deepEqual(pulled.answers[0].payload, { doctor_rating: ['5'], comment: ['كويس'], concern: ['doctor:wait'] })
  const done = await (await call('POST', '/api/survey/sync', { action: 'done', tokens: [S] }, true)).json()
  assert.equal(done.deleted, 1)
  assert.equal(await env.CERTS.get('sv:' + S), null); assert.equal(await env.CERTS.get('rt:' + S), null)
})
await test('the child page draws a rate button only for a well-formed code', async () => {
  assert.ok(VIEWER.includes("a.href = '/rate/?t=' + encodeURIComponent(r.t)"))
  assert.ok(VIEWER.includes('/^[A-Za-z0-9_-]{8,64}$/.test(String(r.t'))
})

await test('an empty queue is not listed again and again (1,000 lists a day for the account)', async () => {
  const before = env.CERTS.list.bind(env.CERTS)
  let lists = 0
  env.CERTS.list = async (o) => { lists++; return before(o) }
  try {
    for (const q of ['q', 'hm', 'ak', 'up']) {
      await env.CERTS.put('empty:' + q, String(Date.now() - 120000))
      await env.CERTS.put('dirty:' + q, String(Date.now() - 300000))
    }
    for (const k of [...env.CERTS.m.keys()]) if (/^(q|hm|ak|up):/.test(k)) env.CERTS.m.delete(k)
    for (let i = 0; i < 3; i++) {
      for (const p of ['/api/reqs', '/api/reads', '/api/asks', '/api/ups']) {
        const r = await call('GET', p, undefined, true)
        assert.equal(r.status, 200)
      }
    }
    assert.equal(lists, 0)
    // Something put: listed.
    await env.CERTS.put('dirty:q', String(Date.now()))
    await call('GET', '/api/reqs', undefined, true)
    assert.equal(lists, 1)
  } finally { env.CERTS.list = before }
})

await test('the website: its address, links and hours from the Worker settings, only https', async () => {
  const e3 = { CERTS: new KV(), UPLOAD_TOKEN: TOKEN, SITE_HOME: 'https://www.example-clinic.com/',
    SITE_LINKS: JSON.stringify([{ ar: 'الخدمات', en: 'Services', href: 'https://www.example-clinic.com/services.html' },
      { ar: 'x', href: 'javascript:alert(1)' }, { ar: 'y', href: 'http://plain.example/' }]),
    SITE_HOURS: JSON.stringify({ ar: ['السبت: 3:00 م – 6:00 م'], en: ['Saturday: 3:00 PM – 6:00 PM'] }) }
  await e3.CERTS.put('brand', JSON.stringify({ name: 'C' }))
  const b = await (await worker.fetch(new Request('https://x/api/brand'), e3)).json()
  assert.equal(b.site, 'https://www.example-clinic.com/')
  assert.deepEqual(b.links, [{ ar: 'الخدمات', en: 'Services', href: 'https://www.example-clinic.com/services.html' }])
  assert.deepEqual(b.hours, ['السبت: 3:00 م – 6:00 م'])
  // What the program sent wins.
  await e3.CERTS.put('brand', JSON.stringify({ name: 'C', site: 'https://own.example/', hours: ['كل يوم'] }))
  const b2 = await (await worker.fetch(new Request('https://x/api/brand'), e3)).json()
  assert.equal(b2.site, 'https://own.example/'); assert.deepEqual(b2.hours, ['كل يوم'])
  // The doctor and the night logo; the logo's own site, and only it, may send pictures.
  const e4 = { ...e3, SITE_DOCTOR: JSON.stringify({ ar: 'د/ أ', en: 'Dr A', title_ar: 'استشاري', title_en: 'Consultant', x: '<b>' }),
    SITE_LOGO_DARK: 'https://www.example-clinic.com/assets/logo-dark.png' }
  await e4.CERTS.put('brand', JSON.stringify({ name: 'C' }))
  const b4 = await (await worker.fetch(new Request('https://x/api/brand'), e4)).json()
  assert.deepEqual(b4.doctor, { ar: 'د/ أ', en: 'Dr A', title_ar: 'استشاري', title_en: 'Consultant' })
  assert.equal(b4.logo_dark, 'https://www.example-clinic.com/assets/logo-dark.png')
  const pg = await worker.fetch(new Request('https://x/p/abcdefgh12'), e4)
  assert.match(pg.headers.get('Content-Security-Policy'), /img-src data: 'self' https:\/\/www\.example-clinic\.com;/)
  const pg0 = await worker.fetch(new Request('https://x/p/abcdefgh12'), { CERTS: e4.CERTS })
  assert.match(pg0.headers.get('Content-Security-Policy'), /img-src data: 'self';/)
  // No settings: the brand as it was.
  const b3 = await (await worker.fetch(new Request('https://x/api/brand'), { CERTS: e3.CERTS })).json()
  assert.equal(b3.links, undefined)
})

await test('saving the page on a phone: counted with the place and the phone kind, nothing else', async () => {
  const e5 = { CERTS: new KV(), UPLOAD_TOKEN: TOKEN }
  await e5.CERTS.put('p:abcdefgh12', '{}')
  const ua = 'Mozilla/5.0 (Linux; Android 14; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Mobile Safari/537.36'
  const rq = new Request('https://x/api/appstat', { method: 'POST', headers: { 'User-Agent': ua }, body: JSON.stringify({ e: 'install', k: 'p', i: 'abcdefgh12', m: 'SM-A515F' }) })
  Object.defineProperty(rq, 'cf', { value: { country: 'EG', city: 'Alexandria' } })
  assert.equal((await worker.fetch(rq, e5)).status, 200)
  const r = await (await worker.fetch(new Request('https://x/api/appstats', { headers: { Authorization: 'Bearer ' + TOKEN } }), e5)).json()
  assert.equal(r.install, 1)
  const x = r.by.install
  assert.equal(x.n, 1); assert.deepEqual(x.cc, { EG: 1 }); assert.deepEqual(x.ci, { 'Alexandria, EG': 1 })
  assert.deepEqual(x.dv, { android: 1 }); assert.deepEqual(x.os, { 'Android 14': 1 }); assert.deepEqual(x.br, { Chrome: 1 }); assert.deepEqual(x.md, { 'SM-A515F': 1 })
  // A model that is not a model is not kept.
  await e5.CERTS.put('p:abcdefgh13', '{}')
  await worker.fetch(new Request('https://x/api/appstat', { method: 'POST', headers: { 'User-Agent': 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) Safari/604.1' }, body: JSON.stringify({ e: 'install', k: 'p', i: 'abcdefgh13', m: '<b>x</b>' }) }), e5)
  const y = (await (await worker.fetch(new Request('https://x/api/appstats', { headers: { Authorization: 'Bearer ' + TOKEN } }), e5)).json()).by.install
  assert.equal(y.md.iPhone, 1); assert.equal(y.os['iOS 18'], 1); assert.equal(y.dv.iphone, 1); assert.ok(!('<b>x</b>' in y.md))
})

await test('WhatsApp code on a new phone: off unless the clinic turns it on; then a code, a phone mark, and the program sends it', async () => {
  const e6 = { CERTS: new KV(), UPLOAD_TOKEN: TOKEN }
  const c6 = (method, path, body, auth) => worker.fetch(new Request('https://x' + path, { method,
    headers: { 'Content-Type': 'application/json', ...(auth ? { Authorization: 'Bearer ' + TOKEN } : {}) },
    body: body === undefined ? undefined : JSON.stringify(body) }), e6)
  // off (the default): the page opens as before
  assert.equal((await c6('PUT', '/api/p/gateoff123', good, true)).status, 200)
  assert.equal((await c6('POST', '/api/p/gateoff123/open', { check: 'a'.repeat(64) })).status, 200)
  // on: the right birth date alone asks for a code; nothing of the page comes back
  assert.equal((await c6('PUT', '/api/p/gateon1234', { ...good, gate: 'wa', send: 'desk' }, true)).status, 200)
  let r = await c6('POST', '/api/p/gateon1234/open', { check: 'a'.repeat(64) })
  assert.equal(r.status, 403)
  let j = await r.json()
  assert.equal(j.need, 'wa'); assert.equal(j.send, 'desk'); assert.ok(!('ct' in j))
  // a wrong birth date never makes a code
  assert.equal((await c6('POST', '/api/p/gateon1234/open', { check: 'b'.repeat(64) })).status, 401)
  // the program pulls the code (it knows the number; the Worker does not)
  assert.equal((await c6('GET', '/api/codes')).status, 401)
  const codes = (await (await c6('GET', '/api/codes', undefined, true)).json()).codes
  assert.equal(codes.length, 1); assert.equal(codes[0].kind, 'p'); assert.equal(codes[0].id, 'gateon1234'); assert.match(codes[0].code, /^[0-9]{6}$/)
  assert.ok(!/01[0125][0-9]{8}/.test(JSON.stringify([...e6.CERTS.m.values()])), 'no phone number in what the Worker keeps')
  // other steps on the page also need the phone mark
  assert.equal((await c6('POST', '/api/p/gateon1234/req', { check: 'a'.repeat(64), t: 'appt' })).status, 403)
  // a wrong code counts down; the right one gives this phone its mark
  const wrong = codes[0].code === '000000' ? '111111' : '000000'
  r = await c6('POST', '/api/p/gateon1234/code', { check: 'a'.repeat(64), code: wrong })
  assert.equal(r.status, 401); assert.equal((await r.json()).left, 4)
  assert.equal((await c6('POST', '/api/p/gateon1234/code', { check: 'b'.repeat(64), code: codes[0].code })).status, 401)
  r = await c6('POST', '/api/p/gateon1234/code', { check: 'a'.repeat(64), code: codes[0].code })
  assert.equal(r.status, 200)
  const dev = (await r.json()).dev
  assert.match(dev, /^[A-Za-z0-9_-]{43}$/)
  assert.ok(![...e6.CERTS.m.keys()].some(k => k.includes(dev)), 'only a hash of the mark is kept')
  // the code works once
  assert.equal((await c6('POST', '/api/p/gateon1234/code', { check: 'a'.repeat(64), code: codes[0].code })).status, 410)
  // with the mark the page opens
  r = await c6('POST', '/api/p/gateon1234/open', { check: 'a'.repeat(64), dev })
  assert.equal(r.status, 200); assert.ok((await r.json()).ct)
  assert.equal((await c6('POST', '/api/p/gateon1234/open', { check: 'a'.repeat(64), dev: 'x'.repeat(43) })).status, 403)
  // the program clears the code it sent, and can clear every phone (a new designated guardian)
  const keys = (await (await c6('GET', '/api/codes', undefined, true)).json()).codes.map(c => c.key)
  assert.equal((await (await c6('DELETE', '/api/codes', { keys }, true)).json()).deleted, keys.length)
  assert.equal((await c6('POST', '/api/devclear', { kind: 'p', id: 'gateon1234' })).status, 401)
  assert.equal((await (await c6('POST', '/api/devclear', { kind: 'p', id: 'gateon1234' }, true)).json()).cleared, 1)
  assert.equal((await c6('POST', '/api/p/gateon1234/open', { check: 'a'.repeat(64), dev })).status, 403)
})

await test('every button that checks the birth date counts toward the same locks (the code box too)', async () => {
  const K = new KV(); const e7 = { CERTS: K, UPLOAD_TOKEN: TOKEN }
  const c7 = (path, body) => worker.fetch(new Request('https://x' + path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }), e7)
  await worker.fetch(new Request('https://x/api/p/allbtns12', { method: 'PUT', headers: { Authorization: 'Bearer ' + TOKEN }, body: JSON.stringify({ ...good, asks: ['appt'] }) }), e7)
  const routes = ['/open', '/req', '/pay', '/read', '/ask', '/up', '/code']
  // five wrong dates across different buttons lock every button
  for (let i = 0; i < 5; i++) assert.equal((await c7('/api/p/allbtns12' + routes[i + 2], { check: 'e'.repeat(64) })).status, 401)
  for (const r of routes) assert.equal((await c7('/api/p/allbtns12' + r, { check: 'a'.repeat(64) })).status, 429, r + ' locked after five wrong dates')
  // the day's cap counts the code box as well: twenty wrong through it alone lock the page for the day
  await K.delete('f:p:allbtns12'); await K.delete('d:p:allbtns12:' + new Date().toISOString().slice(0, 10))
  for (let i = 0; i < 20; i++) { await K.delete('f:p:allbtns12'); assert.equal((await c7('/api/p/allbtns12/code', { check: 'e'.repeat(64), code: '123456' })).status, 401) }
  await K.delete('f:p:allbtns12')
  const r = await c7('/api/p/allbtns12/open', { check: 'a'.repeat(64) })
  assert.equal(r.status, 429); assert.equal((await r.json()).day, 1)
})

await test('waiting requests get names nobody can guess (no Math.random)', async () => {
  const src = readFileSync(new URL('../worker.js', import.meta.url), 'utf8').split('const VIEWER')[0]
  assert.ok(!/now\.toString\(36\) \+ Math\.random/.test(src))
})

console.log(`${passed} passed`)
