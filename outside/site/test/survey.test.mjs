// node outside/site/test/survey.test.mjs — the survey on the clinic's own
// site (WEBSITE_PLAN.md م-٩), against an in-memory KV.
import assert from 'node:assert/strict';
import worker from '../worker.js';
import { build } from '../build-rate.mjs';
import { readFileSync } from 'node:fs';

const KEY = 'k'.repeat(40);
const m = new Map();
const SITE = {
  async get(k) { return m.has(k) ? m.get(k) : null; },
  async put(k, v) { m.set(k, v); },
  async delete(k) { m.delete(k); },
  async list({ prefix }) { return { keys: [...m.keys()].filter((k) => k.startsWith(prefix)).map((name) => ({ name })) }; },
};
const env = { SITE, SITE_SYNC_KEY: KEY };
const call = (path, init = {}) => worker.fetch(new Request('https://growell.example' + path, init), env);
const auth = { Authorization: 'Bearer ' + KEY, 'Content-Type': 'application/json' };
const sync = (body, headers = auth) => call('/api/survey/sync', { method: 'POST', headers, body: JSON.stringify(body) });

// The page is the survey page itself, made from outside/survey.
const page = await call('/rate/?t=abcdefgh12');
assert.equal(page.status, 200);
assert.match(page.headers.get('Content-Type'), /text\/html/);
const html = await page.text();
assert.ok(html.includes("fetch('/api/survey?t='"));
assert.ok(!html.includes('<script src='));
assert.equal(readFileSync(new URL('../rate_page.js', import.meta.url), 'utf8'), build(),
  'rate_page.js is old: run node outside/site/build-rate.mjs');

// Only the program, with the key, puts surveys up.
const T = 'tok_abcdefgh12_abcdefgh';
assert.equal((await sync({ action: 'push', surveys: [] }, { 'Content-Type': 'application/json' })).status, 401);
assert.equal((await sync({ action: 'push', surveys: [] }, { Authorization: 'Bearer ' + 'x'.repeat(40) })).status, 401);
const config = { intro: 'رأيك', unit: 'العيادة', steps: [{ key: 'doctor', kind: 'stars', builtin: true }], labels: {} };
let r = await (await sync({ action: 'push', brand: { name: 'GROWELL' },
  surveys: [{ token: T, config, days: 30 }, { token: 'bad token!', config }] })).json();
assert.deepEqual(r.pushed, [T]);

// The family reads it, and nothing else.
assert.equal((await call('/api/survey?t=nothere123')).status, 404);
r = await (await call('/api/survey?t=' + T)).json();
assert.equal(r.ok, true);
assert.equal(r.done, false);
assert.equal(r.brand.name, 'GROWELL');
assert.deepEqual(r.survey, config);

// Answers: only the known fields, once per code.
const answer = (answers) => call('/api/survey', { method: 'POST', body: JSON.stringify({ t: T, answers }) });
assert.equal((await call('/api/survey', { method: 'POST', body: JSON.stringify({ t: 'nothere123_abcdefghijk', answers: { nps: 9 } }) })).status, 404);
assert.equal((await answer({ doctor_rating: 5, comment: 'شكراً', child_name: 'x', a_q3: 'yes' })).status, 200);
assert.equal((await (await answer({ doctor_rating: 1 })).json()).already, true);
assert.equal((await (await call('/api/survey?t=' + T)).json()).done, true);

// The program collects it, and then it is gone from here.
r = await (await sync({ action: 'pull' })).json();
assert.equal(r.answers.length, 1);
assert.deepEqual(r.answers[0].payload, { doctor_rating: ['5'], comment: ['شكراً'], a_q3: ['yes'] });
assert.equal((await sync({ action: 'pull' }, {})).status, 401);
assert.equal((await (await sync({ action: 'done', tokens: [T] })).json()).deleted, 1);
assert.equal((await (await sync({ action: 'pull' })).json()).answers.length, 0);
assert.equal((await call('/api/survey?t=' + T)).status, 404);

// A survey past its days is not opened.
m.set('sv:old_abcdefgh_abcdefgh12', JSON.stringify({ config, expires_at: '2020-01-01T00:00:00Z' }));
assert.equal((await call('/api/survey?t=old_abcdefgh_abcdefgh12')).status, 404);
// A short code is never put up nor opened.
m.set('sv:short12345', JSON.stringify({ config, expires_at: '2099-01-01T00:00:00Z' }));
assert.equal((await call('/api/survey?t=short12345')).status, 404);
assert.deepEqual((await (await sync({ action: 'push', surveys: [{ token: 'short12345', config }] })).json()).pushed, []);
// One address guessing codes is stopped after 30 misses in ten minutes; others are not.
const guess = (ip, t) => worker.fetch(new Request('https://growell.example/api/survey?t=' + t, { headers: { 'CF-Connecting-IP': ip } }), env);
for (let i = 0; i < 30; i++) assert.equal((await guess('203.0.113.7', 'guess_' + String(i).padStart(20, '0'))).status, 404);
assert.equal((await guess('203.0.113.7', 'guess_' + 'x'.repeat(20))).status, 429);
m.set('sv:real_code_abcdefghijklm', JSON.stringify({ config, expires_at: '2099-01-01T00:00:00Z' }));
assert.equal((await guess('198.51.100.7', 'real_code_abcdefghijklm')).status, 200);
// The site's own moves are still there.
assert.equal((await call('/api/ping')).status, 200);
console.log('site survey: ok');
