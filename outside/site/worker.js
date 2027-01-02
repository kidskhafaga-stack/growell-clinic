import RATE_PAGE from './rate_page.js';
import SITE_JS from './site_js.js';
import { privacyPage } from './privacy_page.js';

// The clinic's website side (WEBSITE_PLAN.md م-٤): a Cloudflare Worker with
// one KV namespace (binding SITE) and one secret (SITE_SYNC_KEY).
//
//   GET  /api/site            → what the clinic last published (public)
//   PUT  /api/site            → the clinic program publishes (key)
//   POST /api/booking         → a family asks for an appointment (public)
//   GET  /api/bookings        → the program collects the requests (key)
//   POST /api/bookings/done   → {ids}: kept there, so deleted here (key)
//   GET  /api/availability    → the days, times or places still free (public)
//   PUT  /api/availability    → the program sends what is free (key)
//
// And the survey after a visit, on the clinic's own site (م-٩) — the same
// page and the same moves as the survey page on Vercel (outside/survey), so
// the program talks to either the same way:
//
//   GET  /privacy[?lang=en]   → the clinic's privacy policy (privacy_page.js, م-٢٥)
//   GET  /rate/?t=<code>      → the family's page (rate_page.js)
//   GET  /site.js             → the script the clinic's pages load (site_js.js)
//   GET  /occasions.js        → the seasons' dates for a site with its own decorations
//   GET  /api/survey?t=<code> → the clinic's name and logo, the questions
//   POST /api/survey          → {t, answers}; once per code (public)
//   POST /api/survey/sync     → {action: push | pull | done} (key)
//
// The program inside the clinic is the one that calls; nothing here can
// reach it. Nothing about a child is ever sent here: the site's content is
// the clinic's own, and a booking is the name, phone and wish a family types.
const VERSION = 'site-1';
const MAX_SITE = 20 * 1024 * 1024;
const MAX_BOOKING = 4000;
const BOOKING_DAYS = 30;
const PER_HOUR = 5;          // booking requests one address may send an hour
const MAX_SURVEY_BODY = 20000;
const MAX_SURVEYS = 200;
const MAX_DAYS = 60;
// A survey code is 24 random characters (Feedback.new_token), far too many to
// guess; codes shorter than 20 are refused, and one address that keeps asking
// for codes that are not there is stopped for a while (MISSES_PER_10_MIN).
const TOKEN = /^[A-Za-z0-9_-]{20,64}$/;
const OLD_TOKEN = /^[A-Za-z0-9_-]{8,64}$/;   // clearing only, so nothing is left behind
const MISSES_PER_10_MIN = 30;
const misses = new Map();
function missKey(req) { return (req.headers.get('CF-Connecting-IP') || 'unknown') + ' ' + Math.floor(Date.now() / 600000); }
function blocked(req) { return (misses.get(missKey(req)) || 0) >= MISSES_PER_10_MIN; }
function missed(req) {
  const k = missKey(req);
  misses.set(k, (misses.get(k) || 0) + 1);
  if (misses.size > 5000) { const now = k.split(' ').pop(); for (const x of misses.keys()) if (!x.endsWith(' ' + now)) misses.delete(x); }
}
// The fields a page can send — the same list as outside/survey/api/survey.js.
const FIELD = /^(doctor_rating|service_rating|finance_rating|nps|comment|publish_ok|publish_name|concern|a_q[0-9]{1,4})$/;

const CORS = {
  'Access-Control-Allow-Origin': '*',
  'Access-Control-Allow-Methods': 'GET, POST, OPTIONS',
  'Access-Control-Allow-Headers': 'Content-Type',
};

// Cloudflare's free plan gives the whole account 1,000 KV «list» calls a day,
// shared with the clinic's other Workers, and the program asks every few
// minutes. So a queue is listed only when something was put in it since it
// was last seen empty: a put marks it (`dirty:<q>`), an empty listing notes
// when (`empty:<q>`). KV can take up to a minute to show a new key
// everywhere, so a mark within SETTLE_MS of the last empty listing still
// lists. Two reads instead of a list; reads are 100,000 a day.
const SETTLE_MS = 60000;

async function markQueue(ns, q) {
  // Same key twice in a second is refused by KV; that mark is just as fresh.
  try { await ns.put('dirty:' + q, String(Date.now())); } catch (e) { /* see above */ }
}

async function listQueue(ns, q, opts) {
  if (!opts.cursor) {
    const [m, e] = await Promise.all([ns.get('dirty:' + q), ns.get('empty:' + q)]);
    if (e && Number(m || 0) <= Number(e) - SETTLE_MS) return { keys: [], list_complete: true };
  }
  const started = Date.now();
  const l = await ns.list(opts);
  if (!opts.cursor && !l.keys.length) {
    try { await ns.put('empty:' + q, String(started)); } catch (e) { /* noted a second ago */ }
  }
  return l;
}

function json(body, status = 200, extra = {}) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json; charset=utf-8',
               'Cache-Control': 'no-store', ...extra },
  });
}

// The same length, compared one character at a time to the end.
function sameKey(given, expected) {
  if (!expected || typeof given !== 'string' || given.length !== expected.length) return false;
  let diff = 0;
  for (let i = 0; i < expected.length; i++) diff |= given.charCodeAt(i) ^ expected.charCodeAt(i);
  return diff === 0;
}

function authed(req, env) {
  const h = req.headers.get('Authorization') || '';
  return h.startsWith('Bearer ') && sameKey(h.slice(7), env.SITE_SYNC_KEY || '');
}

function text(v, max) {
  return typeof v === 'string' ? v.replace(/[\u0000-\u001f\u007f]/g, ' ').trim().slice(0, max) : '';
}

// ---------------------------------------------- the free places (م-١٧)
// The program sends what is free every few minutes; between two sends, the
// requests this Worker has taken and the program has not collected yet are
// taken off here, so two families do not get the same place.
const MAX_AVAILABILITY = 200000;
const HHMM = /^([01]\d|2[0-3]):[0-5]\d$/;
const DAYSTR = /^\d{4}-\d{2}-\d{2}$/;

function cleanAvailability(raw) {
  if (!raw || typeof raw !== 'object' || !Array.isArray(raw.days)) return null;
  const mode = raw.mode === 'number' ? 'number' : 'time';
  const days = [];
  for (const x of raw.days.slice(0, 62)) {
    if (!x || !DAYSTR.test(x.d || '')) continue;
    if (mode === 'time') days.push({ d: x.d, slots: (Array.isArray(x.slots) ? x.slots : []).filter((t) => HHMM.test(t)).slice(0, 200) });
    else if (x.open === true) days.push({ d: x.d, open: true });
    else days.push({ d: x.d, left: Math.max(0, parseInt(x.left, 10) || 0) });
  }
  return { mode, at: String(raw.at || '').slice(0, 25), days };
}

async function keepAvailability(env, raw) {
  const clean = raw ? cleanAvailability(raw) : null;
  if (clean) await env.SITE.put('availability', JSON.stringify(clean));
  else await env.SITE.delete('availability');
}

async function liveAvailability(env) {
  const kept = await env.SITE.get('availability');
  if (!kept) return null;
  const live = JSON.parse(kept);
  const today = new Date().toISOString().slice(0, 10);
  live.days = live.days.filter((x) => x.d >= today);
  const listed = await listQueue(env.SITE, 'bk', { prefix: 'bk:' });
  for (const k of listed.keys) {
    const v = await env.SITE.get(k.name);
    if (!v) continue;
    const b = JSON.parse(v);
    const day = live.days.find((x) => x.d === b.wanted_date);
    if (!day) continue;
    if (day.slots) day.slots = day.slots.filter((t) => t !== b.wanted_time);
    else if (typeof day.left === 'number') day.left = Math.max(0, day.left - 1);
  }
  return live;
}

function stillFree(live, booking) {
  const day = live.days.find((x) => x.d === booking.wanted_date);
  if (!day) return false;
  if (live.mode === 'time') return day.slots.includes(booking.wanted_time);
  return day.open === true || day.left > 0;
}

function cleanBooking(raw) {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return null;
  if (text(raw.website, 10)) return null;       // the hidden field a robot fills
  const name = text(raw.name, 120);
  const phone = text(raw.phone, 30).replace(/[^\d+]/g, '');
  const digits = phone.replace(/\D/g, '');
  if (!name || digits.length < 8 || digits.length > 15) return null;
  const wanted = /^\d{4}-\d{2}-\d{2}$/.test(raw.wanted_date || '') ? raw.wanted_date : '';
  const at = wanted && HHMM.test(raw.wanted_time || '') ? raw.wanted_time : '';
  return { name, phone, wanted_date: wanted, wanted_time: at, message: text(raw.message, 1000),
           lang: raw.lang === 'en' ? 'en' : 'ar' };
}

async function readJson(req, max) {
  const body = await req.text();
  if (body.length > max) return { tooBig: true };
  try { return { value: JSON.parse(body) }; } catch (e) { return { bad: true }; }
}

function cleanAnswers(raw) {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return null;
  const out = {};
  for (const [key, value] of Object.entries(raw)) {
    if (!FIELD.test(key)) continue;
    const list = Array.isArray(value) ? value : [value];
    const kept = list.filter((v) => typeof v === 'string' || typeof v === 'number')
      .map((v) => String(v).slice(0, 2000)).slice(0, 20);
    if (kept.length) out[key] = kept;
  }
  return out;
}

async function liveSurvey(env, t) {
  const raw = await env.SITE.get(`sv:${t}`);
  if (!raw) return null;
  const row = JSON.parse(raw);
  return new Date(row.expires_at) < new Date() ? null : row;
}

async function survey(req, env, path) {
  if (path === '/api/survey' && req.method === 'GET') {
    const t = new URL(req.url).searchParams.get('t') || '';
    if (blocked(req)) return json({ ok: false, error: 'later' }, 429);
    const row = TOKEN.test(t) ? await liveSurvey(env, t) : null;
    if (!row) { missed(req); return json({ ok: false }, 404); }
    const brand = await env.SITE.get('survey_brand');
    return json({ ok: true, done: !!(await env.SITE.get(`ans:${t}`)),
                  brand: brand ? JSON.parse(brand) : {}, survey: row.config });
  }
  if (path === '/api/survey' && req.method === 'POST') {
    const got = await readJson(req, MAX_SURVEY_BODY);
    const t = got.value ? String(got.value.t || '') : '';
    const answers = got.value ? cleanAnswers(got.value.answers) : null;
    if (blocked(req)) return json({ ok: false, error: 'later' }, 429);
    if (!TOKEN.test(t) || !answers) { missed(req); return json({ ok: false }, 400); }
    const row = await liveSurvey(env, t);
    if (!row) { missed(req); return json({ ok: false }, 404); }
    // One answer per code.
    if (await env.SITE.get(`ans:${t}`)) return json({ ok: true, already: true });
    const left = Math.max(60, Math.floor((new Date(row.expires_at) - Date.now()) / 1000));
    await env.SITE.put(`ans:${t}`, JSON.stringify({ token: t, payload: answers,
      submitted_at: new Date().toISOString() }), { expirationTtl: left });
    await markQueue(env.SITE, 'ans');
    return json({ ok: true });
  }
  if (path === '/api/survey/sync' && req.method === 'POST') {
    if (!authed(req, env)) return json({ ok: false }, 401);
    const got = await readJson(req, MAX_SITE);
    const body = (got.value && typeof got.value === 'object') ? got.value : {};
    if (body.action === 'push') {
      if (body.brand && typeof body.brand === 'object') await env.SITE.put('survey_brand', JSON.stringify(body.brand));
      const pushed = [];
      for (const s of (Array.isArray(body.surveys) ? body.surveys : []).slice(0, MAX_SURVEYS)) {
        if (!s || !TOKEN.test(String(s.token || '')) || !s.config || typeof s.config !== 'object') continue;
        const days = Math.min(Math.max(parseInt(s.days, 10) || 30, 1), MAX_DAYS);
        await env.SITE.put(`sv:${s.token}`, JSON.stringify({ config: s.config,
          expires_at: new Date(Date.now() + days * 86400000).toISOString() }), { expirationTtl: days * 86400 });
        pushed.push(String(s.token));
      }
      return json({ ok: true, pushed });
    }
    if (body.action === 'pull') {
      const listed = await listQueue(env.SITE, 'ans', { prefix: 'ans:' });
      const answers = [];
      for (const k of listed.keys.slice(0, 500)) {
        const v = await env.SITE.get(k.name);
        if (v) answers.push(JSON.parse(v));
      }
      answers.sort((a, b) => (a.submitted_at < b.submitted_at ? -1 : 1));
      return json({ ok: true, answers });
    }
    if (body.action === 'done') {
      const tokens = (Array.isArray(body.tokens) ? body.tokens : []).map(String)
        .filter((t) => OLD_TOKEN.test(t)).slice(0, 500);
      // The survey goes, and its answer with it.
      for (const t of tokens) { await env.SITE.delete(`sv:${t}`); await env.SITE.delete(`ans:${t}`); }
      return json({ ok: true, deleted: tokens.length });
    }
    return json({ ok: false }, 400);
  }
  return null;
}

// The program's season kinds, by the names a site's own decorations use.
const OCCASION_KEYS = { ramadan: 'ramadan', eid_fitr: 'eidFitr', eid_adha: 'eidAdha', newyear: 'newyear' };
const DAY = /^\d{4}-\d{2}-\d{2}$/;

// {ramadan: [[from, to], ...], eidFitr: [...], ...} — every kind present, so
// a season the clinic took off (or switched off) stops on the site too. A
// season with no end lasts a day; one with no start is not sent.
function occasionDates(seasons) {
  const out = {};
  for (const k of Object.values(OCCASION_KEYS)) out[k] = [];
  for (const x of Array.isArray(seasons) ? seasons : []) {
    const k = x && OCCASION_KEYS[x.kind];
    if (!k || x.on === false || !DAY.test(String(x.from || ''))) continue;
    const to = DAY.test(String(x.to || '')) ? x.to : x.from;
    out[k].push([x.from, to]);
  }
  return out;
}

function newId() {
  const b = new Uint8Array(12);
  crypto.getRandomValues(b);
  return Array.from(b, (x) => x.toString(16).padStart(2, '0')).join('');
}

export default {
  async fetch(req, env) {
    const url = new URL(req.url);
    const path = url.pathname.replace(/\/+$/, '') || '/';
    if (req.method === 'OPTIONS') return new Response(null, { status: 204, headers: CORS });

    if (path === '/api/ping') return json({ ok: true, version: VERSION });

    // The script the clinic's own pages load (WEBSITE_PLAN.md م-٦). Served
    // from here, so a page loads it once by this address and every later
    // version arrives with the Worker — nobody copies a new file onto the
    // website again. Five minutes in a browser's cache, so an update shows
    // the same day.
    if (path === '/site.js' && req.method === 'GET') {
      return new Response(SITE_JS, { headers: {
        'Content-Type': 'application/javascript; charset=utf-8',
        'Cache-Control': 'public, max-age=300', ...CORS } });
    }

    // The seasons' dates for a website that draws its own decorations (WEBSITE
    // م-٢٣): its pages load assets/occasions.js (their own dates) and then
    // this, which replaces the dates with the ones written in the program —
    // the program decides how long each greeting shows, the site keeps its
    // look and its wording. Kept apart at publish time, so this never reads
    // the whole site. Before the first publish it changes nothing.
    if (path === '/occasions.js' && req.method === 'GET') {
      const dates = await env.SITE.get('occasions');
      const body = dates
        ? '(function(){var d=' + dates + ',O=window.OCCASIONS||{};O.dates=O.dates||{};O.mode=O.mode||{};' +
          'for(var k in d){O.dates[k]=d[k];O.mode[k]="auto";}O.fromProgram=true;window.OCCASIONS=O;})();\n'
        : '/* nothing published yet: the page keeps its own dates */\n';
      return new Response(body, { headers: {
        'Content-Type': 'application/javascript; charset=utf-8',
        'Cache-Control': 'public, max-age=300', ...CORS } });
    }

    // The family's survey page — on the same address as the site's Worker,
    // so a clinic that routes it under its own domain has it on its site.
    if (path === '/rate' && req.method === 'GET') {
      return new Response(RATE_PAGE, { headers: {
        'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-store',
        'Referrer-Policy': 'no-referrer', 'X-Robots-Tag': 'noindex, nofollow' } });
    }
    // The clinic's privacy policy (م-٢٥): the address Meta asks for before it
    // reviews the app that carries the clinic's messages, and the page a
    // family reads. The clinic's name and phone are what it last published.
    if (path === '/privacy' && req.method === 'GET') {
      let site = null;
      try { site = JSON.parse((await env.SITE.get('site')) || 'null'); } catch (e) { site = null; }
      return new Response(privacyPage(site, url.searchParams.get('lang') === 'en' ? 'en' : 'ar'), {
        headers: { 'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'public, max-age=300' } });
    }
    if (path.startsWith('/api/survey')) {
      const answered = await survey(req, env, path);
      if (answered) return answered;
    }

    if (path === '/api/site') {
      if (req.method === 'GET') {
        const site = await env.SITE.get('site');
        if (!site) return json({ ok: false, empty: true }, 404, CORS);
        return new Response(site, { headers: { 'Content-Type': 'application/json; charset=utf-8',
          'Cache-Control': 'public, max-age=60', ...CORS } });
      }
      if (req.method === 'PUT') {
        if (!authed(req, env)) return json({ ok: false }, 401);
        const got = await readJson(req, MAX_SITE);
        if (got.tooBig) return json({ ok: false, error: 'too_big' }, 413);
        if (got.bad || !got.value || got.value.version !== VERSION) return json({ ok: false, error: 'bad' }, 400);
        await env.SITE.put('site', JSON.stringify(got.value));
        await env.SITE.put('occasions', JSON.stringify(occasionDates(got.value.seasons)));
        await keepAvailability(env, got.value.availability);
        return json({ ok: true });
      }
      return json({ ok: false }, 405);
    }

    if (path === '/api/availability') {
      if (req.method === 'GET') {
        const live = await liveAvailability(env);
        return json(live ? { ok: true, ...live } : { ok: true, off: true }, 200,
          { ...CORS, 'Cache-Control': 'no-store' });
      }
      if (req.method === 'PUT') {
        if (!authed(req, env)) return json({ ok: false }, 401);
        const got = await readJson(req, MAX_AVAILABILITY);
        if (got.tooBig) return json({ ok: false, error: 'too_big' }, 413);
        if (got.bad || !got.value) return json({ ok: false, error: 'bad' }, 400);
        await keepAvailability(env, got.value.off ? null : got.value);
        return json({ ok: true });
      }
      return json({ ok: false }, 405);
    }

    if (path === '/api/booking' && req.method === 'POST') {
      const ip = req.headers.get('CF-Connecting-IP') || 'unknown';
      const hour = Math.floor(Date.now() / 3600000);
      const rlKey = `rl:${ip}:${hour}`;
      const used = parseInt((await env.SITE.get(rlKey)) || '0', 10);
      if (used >= PER_HOUR) return json({ ok: false, error: 'later' }, 429, CORS);
      const got = await readJson(req, MAX_BOOKING);
      const booking = got.value ? cleanBooking(got.value) : null;
      if (!booking) return json({ ok: false, error: 'bad' }, 400, CORS);
      // With the free places on, only a day (and a time) still free is taken.
      const live = await liveAvailability(env);
      if (live && !stillFree(live, booking)) return json({ ok: false, error: 'full' }, 409, CORS);
      await env.SITE.put(rlKey, String(used + 1), { expirationTtl: 3600 });
      const id = newId();
      booking.id = id;
      booking.at = new Date().toISOString();
      await env.SITE.put(`bk:${id}`, JSON.stringify(booking), { expirationTtl: BOOKING_DAYS * 86400 });
      await markQueue(env.SITE, 'bk');
      return json({ ok: true }, 200, CORS);
    }

    if (path === '/api/bookings' && req.method === 'GET') {
      if (!authed(req, env)) return json({ ok: false }, 401);
      const listed = await listQueue(env.SITE, 'bk', { prefix: 'bk:' });
      const out = [];
      for (const k of listed.keys) {
        const v = await env.SITE.get(k.name);
        if (v) out.push(JSON.parse(v));
      }
      return json({ ok: true, bookings: out });
    }

    if (path === '/api/bookings/done' && req.method === 'POST') {
      if (!authed(req, env)) return json({ ok: false }, 401);
      const got = await readJson(req, 100000);
      const ids = got.value && Array.isArray(got.value.ids) ? got.value.ids : [];
      for (const id of ids) if (/^[0-9a-f]{24}$/.test(id)) await env.SITE.delete(`bk:${id}`);
      return json({ ok: true });
    }

    return json({ ok: false }, 404);
  },
};
