// The clinic's website side (WEBSITE_PLAN.md م-٤): a Cloudflare Worker with
// one KV namespace (binding SITE) and one secret (SITE_SYNC_KEY).
//
//   GET  /api/site            → what the clinic last published (public)
//   PUT  /api/site            → the clinic program publishes (key)
//   POST /api/booking         → a family asks for an appointment (public)
//   GET  /api/bookings        → the program collects the requests (key)
//   POST /api/bookings/done   → {ids}: kept there, so deleted here (key)
//
// The program inside the clinic is the one that calls; nothing here can
// reach it. Nothing about a child is ever sent here: the site's content is
// the clinic's own, and a booking is the name, phone and wish a family types.
const VERSION = 'site-1';
const MAX_SITE = 20 * 1024 * 1024;
const MAX_BOOKING = 4000;
const BOOKING_DAYS = 30;
const PER_HOUR = 5;          // booking requests one address may send an hour

const CORS = {
  'Access-Control-Allow-Origin': '*',
  'Access-Control-Allow-Methods': 'GET, POST, OPTIONS',
  'Access-Control-Allow-Headers': 'Content-Type',
};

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

function cleanBooking(raw) {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return null;
  if (text(raw.website, 10)) return null;       // the hidden field a robot fills
  const name = text(raw.name, 120);
  const phone = text(raw.phone, 30).replace(/[^\d+]/g, '');
  const digits = phone.replace(/\D/g, '');
  if (!name || digits.length < 8 || digits.length > 15) return null;
  const wanted = /^\d{4}-\d{2}-\d{2}$/.test(raw.wanted_date || '') ? raw.wanted_date : '';
  return { name, phone, wanted_date: wanted, message: text(raw.message, 1000),
           lang: raw.lang === 'en' ? 'en' : 'ar' };
}

async function readJson(req, max) {
  const body = await req.text();
  if (body.length > max) return { tooBig: true };
  try { return { value: JSON.parse(body) }; } catch (e) { return { bad: true }; }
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
      await env.SITE.put(rlKey, String(used + 1), { expirationTtl: 3600 });
      const id = newId();
      booking.id = id;
      booking.at = new Date().toISOString();
      await env.SITE.put(`bk:${id}`, JSON.stringify(booking), { expirationTtl: BOOKING_DAYS * 86400 });
      return json({ ok: true }, 200, CORS);
    }

    if (path === '/api/bookings' && req.method === 'GET') {
      if (!authed(req, env)) return json({ ok: false }, 401);
      const listed = await env.SITE.list({ prefix: 'bk:' });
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
