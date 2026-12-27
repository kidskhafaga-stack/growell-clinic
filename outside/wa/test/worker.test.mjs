// node outside/wa/test/worker.test.mjs — the relay against an in-memory KV.
import assert from 'node:assert/strict';
import { createHmac } from 'node:crypto';
import worker from '../worker.js';

const KEY = 'k'.repeat(40);
function kv() {
  const m = new Map();
  return {
    m,
    async get(k) { return m.has(k) ? m.get(k) : null; },
    async put(k, v) { m.set(k, v); },
    async delete(k) { m.delete(k); },
    async list({ prefix, limit = 1000 }) {
      const keys = [...m.keys()].filter((k) => k.startsWith(prefix)).sort();
      return { keys: keys.slice(0, limit).map((name) => ({ name })), list_complete: keys.length <= limit };
    },
  };
}
const env = { WA: kv(), WA_RELAY_KEY: KEY };
const call = (path, init = {}) => worker.fetch(new Request('https://wa.example' + path, init), env);
const auth = { Authorization: 'Bearer ' + KEY };

// The handshake: refused until the program sends its word, then exact.
const hs = (word) => call(`/meta?hub.mode=subscribe&hub.verify_token=${word}&hub.challenge=abc123`);
assert.equal((await hs('secret-word')).status, 403);
assert.equal((await call('/api/config', { method: 'PUT', body: '{"verify_token":"secret-word"}' })).status, 401);
assert.equal((await call('/api/config', { method: 'PUT', headers: auth, body: '{"verify_token":"secret-word"}' })).status, 200);
assert.equal((await hs('wrong-word')).status, 403);
const ok = await hs('secret-word');
assert.equal(ok.status, 200);
assert.equal(await ok.text(), 'abc123');

// A delivery is kept byte for byte, with its signature; one with none is not.
const body = JSON.stringify({ object: 'whatsapp_business_account', entry: [{ id: '1', changes: [] }], note: 'عربي ✓' });
const sig = 'sha256=' + createHmac('sha256', 'app-secret').update(body).digest('hex');
assert.equal((await call('/meta', { method: 'POST', body })).status, 403);
assert.equal((await call('/meta', { method: 'POST', headers: { 'X-Hub-Signature-256': 'sha256=zz' }, body })).status, 403);
assert.equal((await call('/meta', { method: 'POST', headers: { 'X-Hub-Signature-256': sig }, body })).status, 200);
assert.equal((await call('/meta', { method: 'POST', headers: { 'X-Hub-Signature-256': sig }, body: 'x'.repeat(600 * 1024) })).status, 413);

// The program collects with the key only, gets the same bytes, then clears them.
assert.equal((await call('/api/events')).status, 401);
assert.equal((await call('/api/events', { headers: { Authorization: 'Bearer ' + 'x'.repeat(40) } })).status, 401);
let got = await (await call('/api/events', { headers: auth })).json();
assert.equal(got.events.length, 1);
assert.equal(got.events[0].sig, sig);
assert.equal(Buffer.from(got.events[0].body, 'base64').toString('utf8'), body);
assert.equal((await (await call('/api/ping', { headers: auth })).json()).waiting, 1);
await call('/api/events/done', { method: 'POST', headers: auth, body: JSON.stringify({ ids: [got.events[0].id, '../bad'] }) });
got = await (await call('/api/events', { headers: auth })).json();
assert.equal(got.events.length, 0);

// In order, and a full queue asks Meta to come back later.
for (let i = 0; i < 3; i++) await call('/meta', { method: 'POST', headers: { 'X-Hub-Signature-256': sig }, body: String(i) });
got = await (await call('/api/events', { headers: auth })).json();
assert.deepEqual(got.events.map((e) => Buffer.from(e.body, 'base64').toString()), ['0', '1', '2']);
for (let i = 0; i < 1000; i++) env.WA.m.set('ev:zz' + String(i).padStart(8, '0') + 'aaaaaaaaaaaa', '{}');
assert.equal((await call('/meta', { method: 'POST', headers: { 'X-Hub-Signature-256': sig }, body })).status, 503);

// No key set on the Worker: nothing opens.
const bare = { WA: kv() };
assert.equal((await worker.fetch(new Request('https://wa.example/api/events', { headers: { Authorization: 'Bearer ' } }), bare)).status, 401);
// The linking page: only with two numeric ids, which it carries and nothing else.
assert.equal((await call('/connect')).status, 400);
assert.equal((await call('/connect?app=123456&config=<script>')).status, 400);
const page = await call('/connect?app=123456789&config=987654321');
assert.equal(page.status, 200);
const html = await page.text();
assert.ok(html.includes("appId: '123456789'") && html.includes("config_id: '987654321'"));
assert.ok(html.includes("featureType: 'whatsapp_business_app_onboarding'"));
assert.ok(!html.includes(KEY));
console.log('wa relay: ok');
