// node outside/site/test/worker.test.mjs — the Worker against an in-memory KV.
import assert from 'node:assert/strict';
import worker from '../worker.js';
import { readFileSync } from 'node:fs';
import { buildSiteJs } from '../build-rate.mjs';

const KEY = 'k'.repeat(40);
function kv() {
  const m = new Map();
  return {
    m,
    async get(k) { return m.has(k) ? m.get(k) : null; },
    async put(k, v) { m.set(k, v); },
    async delete(k) { m.delete(k); },
    async list({ prefix }) { return { keys: [...m.keys()].filter((k) => k.startsWith(prefix)).map((name) => ({ name })) }; },
  };
}
const env = { SITE: kv(), SITE_SYNC_KEY: KEY };
const call = (path, init = {}) => worker.fetch(new Request('https://site.example' + path, init), env);
const auth = { Authorization: 'Bearer ' + KEY };

// Nothing published yet.
assert.equal((await call('/api/site')).status, 404);
// Before a publish, /occasions.js leaves the page's own dates alone.
assert.match(await (await call('/occasions.js')).text(), /^\/\*/);
// Publishing needs the key, and the right version.
assert.equal((await call('/api/site', { method: 'PUT', body: '{"version":"site-1"}' })).status, 401);
assert.equal((await call('/api/site', { method: 'PUT', headers: { Authorization: 'Bearer ' + 'x'.repeat(40) }, body: '{"version":"site-1"}' })).status, 401);
assert.equal((await call('/api/site', { method: 'PUT', headers: auth, body: '{"version":"other"}' })).status, 400);
const site = { version: 'site-1', services: [{ title_ar: 'كشف' }] };
assert.equal((await call('/api/site', { method: 'PUT', headers: auth, body: JSON.stringify(site) })).status, 200);
const got = await call('/api/site');
assert.equal(got.status, 200);
assert.equal(got.headers.get('Access-Control-Allow-Origin'), '*');
assert.deepEqual(await got.json(), site);

// The seasons' dates, for a site that draws its own decorations (م-٢٣):
// every kind it knows is sent, so one the clinic took off stops too.
const withSeasons = { ...site, seasons: [
  { kind: 'ramadan', on: true, from: '2027-02-07', to: '2027-03-08' },
  { kind: 'eid_fitr', on: true, from: '2027-03-09', to: '' },
  { kind: 'eid_adha', on: false, from: '2027-05-15', to: '2027-05-20' },
  { kind: 'winter', on: true, from: '2027-01-01', to: '2027-01-31' }] };
assert.equal((await call('/api/site', { method: 'PUT', headers: auth, body: JSON.stringify(withSeasons) })).status, 200);
const occ = await call('/occasions.js');
assert.equal(occ.headers.get('Content-Type'), 'application/javascript; charset=utf-8');
const page = { OCCASIONS: { mode: { ramadan: 'off', newyear: 'auto' }, dates: { newyear: '12-15..01-08' }, previewSwitcher: false } };
new Function('window', await occ.text())(page);
assert.deepEqual(page.OCCASIONS.dates, { ramadan: [['2027-02-07', '2027-03-08']], eidFitr: [['2027-03-09', '2027-03-09']], eidAdha: [], newyear: [] });
assert.equal(page.OCCASIONS.mode.ramadan, 'auto');
assert.equal(page.OCCASIONS.previewSwitcher, false);
// A page without its own file still gets a whole object.
const bare = {}; new Function('window', await (await call('/occasions.js')).text())(bare);
assert.deepEqual(bare.OCCASIONS.dates.eidAdha, []);
assert.equal((await call('/api/site', { method: 'PUT', headers: auth, body: JSON.stringify(site) })).status, 200);
// The privacy policy (م-٢٥): Arabic by default, English on ?lang=en, the
// clinic's own name and phone, the deletion part Meta points to, and
// nothing a clinic typed can break out of the page.
{
  const pr = await call('/privacy');
  assert.equal(pr.status, 200);
  assert.match(pr.headers.get('Content-Type'), /text\/html/);
  const ar = await pr.text();
  assert.match(ar, /dir="rtl"/);
  assert.match(ar, /سياسة الخصوصية/);
  assert.match(ar, /id="delete"/);
  assert.match(ar, /٧ أيام/);
  assert.match(ar, /محمي بموجب القانون المصري رقم 82 لسنة 2002/);
  assert.match(ar, /--c:#0f5c66/);
  assert.ok(!ar.includes('class="logo"'));
  const named = { version: 'site-1', clinic: { name_ar: 'عيادة <b>تجربة</b>', name_en: 'Try Clinic', phone: '0100 123 4567' },
    logo: 'data:image/png;base64,iVBORw0KGgo=', look: { colour: '#123456', corners: 'square' } };
  await env.SITE.put('site', JSON.stringify(named));
  const ar2 = await (await call('/privacy')).text();
  assert.match(ar2, /عيادة &lt;b&gt;تجربة&lt;\/b&gt;/);
  assert.ok(!ar2.includes('<b>تجربة</b>'));
  assert.match(ar2, /tel:01001234567/);
  assert.match(ar2, /<img class="logo" src="data:image\/png;base64,iVBORw0KGgo="/);
  assert.match(ar2, /--c:#123456/);
  assert.match(ar2, /--r:6px/);
  // A logo or colour that is not what the program sends never reaches the page.
  await env.SITE.put('site', JSON.stringify({ ...named, logo: 'javascript:alert(1)', look: { colour: 'red;}body{x' } }));
  const bad = await (await call('/privacy')).text();
  assert.ok(!bad.includes('javascript:'));
  assert.ok(!bad.includes('red;}'));
  assert.match(bad, /--c:#0f5c66/);
  const en = await (await call('/privacy?lang=en')).text();
  assert.match(en, /dir="ltr"/);
  assert.match(en, /Privacy policy — Try Clinic/);
  assert.match(en, /id="delete"/);
  await env.SITE.put('site', JSON.stringify(site));
}

// A family's booking: a name and a real number, or nothing.
const book = (b, ip = '1.1.1.1') => call('/api/booking', { method: 'POST', headers: { 'CF-Connecting-IP': ip }, body: JSON.stringify(b) });
assert.equal((await book({ name: 'أم علي', phone: '12' })).status, 400);
assert.equal((await book({ name: 'robot', phone: '01001234567', website: 'spam' })).status, 400);
assert.equal((await book({ name: 'أم علي', phone: '0100 123 4567', wanted_date: '2026-12-30', message: 'كشف' })).status, 200);
// Only the program, with the key, collects them.
assert.equal((await call('/api/bookings')).status, 401);
let list = await (await call('/api/bookings', { headers: auth })).json();
assert.equal(list.bookings.length, 1);
assert.equal(list.bookings[0].phone, '01001234567');
assert.equal(list.bookings[0].wanted_date, '2026-12-30');
// Five an hour from one address, then «later».
for (let i = 0; i < 4; i++) assert.equal((await book({ name: 'x', phone: '01001234567' }, '2.2.2.2')).status, 200);
assert.equal((await book({ name: 'x', phone: '01001234567' }, '2.2.2.2')).status, 200);
assert.equal((await book({ name: 'x', phone: '01001234567' }, '2.2.2.2')).status, 429);
// Collected, so deleted there.
list = await (await call('/api/bookings', { headers: auth })).json();
const ids = list.bookings.map((b) => b.id);
assert.equal((await call('/api/bookings/done', { method: 'POST', headers: auth, body: JSON.stringify({ ids }) })).status, 200);
list = await (await call('/api/bookings', { headers: auth })).json();
assert.equal(list.bookings.length, 0);
// The script the clinic's pages load comes from the Worker itself (م-٦):
// the very site.js, as JavaScript, readable from any site.
const sj = await call('/site.js');
assert.equal(sj.status, 200);
assert.match(sj.headers.get('Content-Type'), /javascript/);
assert.equal(sj.headers.get('Access-Control-Allow-Origin'), '*');
assert.equal(await sj.text(), readFileSync(new URL('../site.js', import.meta.url), 'utf8'));
assert.equal(readFileSync(new URL('../site_js.js', import.meta.url), 'utf8'), buildSiteJs(),
  'site_js.js is old: run node outside/site/build-rate.mjs');
// Loaded from the Worker, it talks to the Worker it came from.
const js = readFileSync(new URL('../site.js', import.meta.url), 'utf8');
assert.ok(js.includes("me.getAttribute('data-api')) || FROM"));
// م-١٧ — the free places. Off: the site's own date box, and any day books.
const free = await (await call('/api/availability')).json();
assert.equal(free.off, true);
const D1 = new Date(Date.now() + 86400000).toISOString().slice(0, 10);
const D2 = new Date(Date.now() + 2 * 86400000).toISOString().slice(0, 10);
assert.equal((await call('/api/availability', { method: 'PUT', body: '{}' })).status, 401);
const times = { mode: 'time', at: 'x', days: [{ d: D1, slots: ['15:00', '15:15', 'bad'] }, { d: D2, slots: [] }] };
assert.equal((await call('/api/availability', { method: 'PUT', headers: auth, body: JSON.stringify(times) })).status, 200);
let live = await (await call('/api/availability')).json();
assert.deepEqual(live.days[0].slots, ['15:00', '15:15']);              // nothing but HH:MM
// A full day, a time not offered, no time at all: refused as «full».
assert.equal((await book({ name: 'أم سارة', phone: '01001234570', wanted_date: D2, wanted_time: '15:00' }, '7.7.7.1')).status, 409);
assert.equal((await book({ name: 'أم سارة', phone: '01001234570', wanted_date: D1, wanted_time: '16:00' }, '7.7.7.1')).status, 409);
assert.equal((await book({ name: 'أم سارة', phone: '01001234570', wanted_date: D1 }, '7.7.7.1')).status, 409);
// A free time is taken — and is gone for the next family at once.
assert.equal((await book({ name: 'أم سارة', phone: '01001234570', wanted_date: D1, wanted_time: '15:00' }, '7.7.7.1')).status, 200);
live = await (await call('/api/availability')).json();
assert.deepEqual(live.days[0].slots, ['15:15']);
assert.equal((await book({ name: 'أم منى', phone: '01001234571', wanted_date: D1, wanted_time: '15:00' }, '7.7.7.2')).status, 409);
list = await (await call('/api/bookings', { headers: auth })).json();
assert.equal(list.bookings.at(-1).wanted_time, '15:00');
// By turn: a count that goes down with each request, then «full».
const turns = { mode: 'number', days: [{ d: D1, left: 1 }, { d: D2, open: true }] };
assert.equal((await call('/api/availability', { method: 'PUT', headers: auth, body: JSON.stringify(turns) })).status, 200);
live = await (await call('/api/availability')).json();
assert.equal(live.days[0].left, 0);                                     // the 15:00 request still waits
await call('/api/bookings/done', { method: 'POST', headers: auth, body: JSON.stringify({ ids: list.bookings.map((b) => b.id) }) });
live = await (await call('/api/availability')).json();
assert.equal(live.days[0].left, 1);
assert.equal((await book({ name: 'أم منى', phone: '01001234571', wanted_date: D1 }, '7.7.7.2')).status, 200);
assert.equal((await book({ name: 'أم هند', phone: '01001234572', wanted_date: D1 }, '7.7.7.3')).status, 409);
assert.equal((await book({ name: 'أم هند', phone: '01001234572', wanted_date: D2 }, '7.7.7.3')).status, 200);
// Turned off from the program — and publishing the site without it, too.
assert.equal((await call('/api/availability', { method: 'PUT', headers: auth, body: '{"off":true}' })).status, 200);
assert.equal((await (await call('/api/availability')).json()).off, true);
assert.equal((await call('/api/site', { method: 'PUT', headers: auth, body: JSON.stringify({ ...site, availability: turns }) })).status, 200);
assert.equal((await (await call('/api/availability')).json()).mode, 'number');
assert.equal((await call('/api/site', { method: 'PUT', headers: auth, body: JSON.stringify(site) })).status, 200);
assert.equal((await (await call('/api/availability')).json()).off, true);

// The free plan's 1,000 «list» calls a day: an empty queue is listed once,
// then not again until something is put in it (or within a minute of that).
{
  const ns = kv();
  let lists = 0;
  const realList = ns.list;
  ns.list = async (o) => { lists++; return realList(o); };
  const e2 = { SITE: ns, SITE_SYNC_KEY: KEY };
  const c2 = (path, init = {}) => worker.fetch(new Request('https://site.example' + path, init), e2);
  const pull = async () => (await (await c2('/api/bookings', { headers: auth })).json()).bookings;
  assert.equal((await pull()).length, 0);
  assert.equal(lists, 1);
  // Long after: the program asks again and again — no list.
  ns.m.set('empty:bk', String(Date.now() - 120000));
  ns.m.set('dirty:bk', String(Date.now() - 300000));
  for (let i = 0; i < 5; i++) assert.equal((await pull()).length, 0);
  assert.equal(lists, 1);
  // A family books: listed, taken, cleared — then quiet again.
  assert.equal((await c2('/api/booking', { method: 'POST', headers: { 'CF-Connecting-IP': '9.9.9.9' },
    body: JSON.stringify({ name: 'أم سلمى', phone: '01001234579' }) })).status, 200);
  const got = await pull();
  assert.equal(got.length, 1);
  await c2('/api/bookings/done', { method: 'POST', headers: auth, body: JSON.stringify({ ids: got.map((b) => b.id) }) });
  assert.equal((await pull()).length, 0);
  const n = lists;
  ns.m.set('empty:bk', String(Date.now() + 1));
  ns.m.set('dirty:bk', String(Date.now() - 61000));
  assert.equal((await pull()).length, 0);
  assert.equal(lists, n);
}
console.log('site worker: ok');
