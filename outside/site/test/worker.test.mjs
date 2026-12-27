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
console.log('site worker: ok');
