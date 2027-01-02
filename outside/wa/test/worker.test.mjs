// node outside/wa/test/worker.test.mjs — the relay against a real SQLite
// (node:sqlite) behind the few D1 calls the Worker makes.
import assert from 'node:assert/strict';
import { createHmac } from 'node:crypto';
import { DatabaseSync } from 'node:sqlite';
import worker from '../worker.js';

const KEY = 'k'.repeat(40);
function d1() {
  const raw = new DatabaseSync(':memory:');
  const stmt = (sql, args = []) => ({
    bind: (...a) => stmt(sql, a),
    async run() { raw.prepare(sql).run(...args); return { success: true }; },
    async all() { return { results: raw.prepare(sql).all(...args) }; },
    async first() { return raw.prepare(sql).get(...args) || null; },
  });
  return {
    raw,
    prepare: (sql) => stmt(sql),
    async batch(list) { const out = []; for (const x of list) out.push(await x.run()); return out; },
  };
}
const env = { DB: d1(), WA_RELAY_KEY: KEY };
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
// Two words (WhatsApp's and the Page app's): either opens the handshake.
await call('/api/config', { method: 'PUT', headers: auth, body: '{"verify_tokens":["secret-word","page-word"]}' });
assert.equal((await hs('page-word')).status, 200);
assert.equal((await hs('secret-word')).status, 200);
assert.equal((await hs('other')).status, 403);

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
const fill = env.DB.raw.prepare("INSERT INTO events (id, at, sig, body) VALUES (?, ?, 'x', 'x')");
for (let i = 0; i < 1000; i++) fill.run('zz' + String(i).padStart(8, '0') + 'aaaaaaaaaaaa', new Date().toISOString());
// A delivery from Meta's own network (Cloudflare's request.cf.asn).
const fromMeta = (init, ip = '157.240.0.1') => {
  const r = new Request('https://wa.example/meta', { method: 'POST', ...init, headers: { ...(init.headers || {}), 'CF-Connecting-IP': ip } });
  Object.defineProperty(r, 'cf', { value: { asn: 32934 } });
  return worker.fetch(r, env);
};
assert.equal((await fromMeta({ headers: { 'X-Hub-Signature-256': sig }, body })).status, 503);
// …but the full Meta lane does not stop the small side lane, nor the other way round.
env.DB.raw.exec('DELETE FROM events');
const fromElsewhere = (ip, extra = {}) => worker.fetch(new Request('https://wa.example/meta', { method: 'POST',
  headers: { 'X-Hub-Signature-256': sig, 'CF-Connecting-IP': ip, ...extra }, body }), env);
// Ten a minute from one address, then 429.
for (let i = 0; i < 10; i++) assert.equal((await fromElsewhere('203.0.113.9')).status, 200);
assert.equal((await fromElsewhere('203.0.113.9')).status, 429);
// A sender cannot claim Meta's lane by writing the header itself.
assert.equal((await fromElsewhere('203.0.113.10', { 'X-Relay-Lane': 'meta' })).status, 200);
assert.equal(env.DB.raw.prepare("SELECT COUNT(*) AS n FROM events WHERE lane = 'other'").get().n, 11);
// Fifty fake deliveries waiting fill only their own lane; Meta's still gets in.
for (let i = 0; i < 39; i++) await fromElsewhere('198.51.100.' + i);
assert.equal((await fromElsewhere('198.51.100.200')).status, 503);
assert.equal((await fromMeta({ headers: { 'X-Hub-Signature-256': sig }, body })).status, 200);
assert.equal(env.DB.raw.prepare("SELECT COUNT(*) AS n FROM events WHERE lane = 'meta'").get().n, 1);

// No key set on the Worker: nothing opens.
const bare = { DB: d1() };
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
// Opened from the program: the answer goes back to that window's origin only.
assert.ok(html.includes('const BACK = "";'));
const back = await (await call('/connect?app=123456789&config=987654321&back=' + encodeURIComponent('http://localhost:5000'))).text();
assert.ok(back.includes('const BACK = "http://localhost:5000";'));
assert.ok(back.includes("type: 'pp-wa-linked'") && back.includes('res.authResponse.code'));
assert.equal((await call('/connect?app=123456789&config=987654321&back=' + encodeURIComponent('javascript:alert(1)'))).status, 400);
assert.equal((await call('/connect?app=123456789&config=987654321&back=' + encodeURIComponent('http://x/";alert(1);"'))).status, 400);
// A week-old delivery (the program off that long) is dropped when collecting.
env.DB.raw.exec('DELETE FROM events');
env.DB.raw.prepare("INSERT INTO events (id, at, sig, body) VALUES ('aaaaaaaaaa000000000000', '2020-01-01T00:00:00Z', 's', 'b')").run();
got = await (await call('/api/events', { headers: auth })).json();
assert.equal(got.events.length, 0);
// More than a page waits: one page, and «more».
const many = env.DB.raw.prepare("INSERT INTO events (id, at, sig, body) VALUES (?, ?, 's', 'b')");
for (let i = 0; i < 205; i++) many.run('bb' + String(i).padStart(8, '0') + 'aaaaaaaaaaaa', new Date().toISOString());
got = await (await call('/api/events', { headers: auth })).json();
assert.equal(got.events.length, 200);
assert.equal(got.more, true);
await call('/api/events/done', { method: 'POST', headers: auth, body: JSON.stringify({ ids: got.events.map((e) => e.id) }) });
assert.equal((await (await call('/api/ping', { headers: auth })).json()).waiting, 5);
console.log('wa relay: ok');
