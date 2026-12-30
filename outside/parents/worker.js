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
//     GET  /api/appstats             كام موبايل حفظ الصفحة/فتح من الأيقونة/فعّل البصمة (أ-١٥)
//     POST /api/appstat              من الصفحة: حدث واحد من دول، من غير أي بيانات
//   من موبايل الأهل:
//     GET  /api/brand
//     GET  /api/<kind>/<id>/meta     طريقة الدخول + التلميح + الـ salt
//     POST /api/<kind>/<id>/open     { check } ← المحتوى المتشفّر. ٥ غلطات = ربع ساعة، و٢٠ في اليوم
//     POST /api/(p|f)/<id>/req       { check, t, k } طلب من العيادة (أ-٥): نفس الـ check، ٦ مستنيين بالكتير، ٣٠ يوم
//     POST /api/(p|f)/<id>/pay       { check, k, rq, m, ref } «دفعت» (§3-ي): إنستاباي أو محفظة ورقم العملية.
//                                    بيتخزن مع الطلبات وبيستنى حد في العيادة يأكد — مفيش حاجة بتتأكد لوحدها.
//   والبرنامج بيسحب الطلبات:  GET /api/reqs  ·  DELETE /api/reqs { keys }
//     POST /api/(p|f)/<id>/read      { check, k, d, w, h, hc } قياس من البيت (أ-١١): نفس الـ check،
//                                    ٤ في اليوم و١٢ مستنيين بالكتير، ٣٠ يوم. العيادة هي اللي بتأكده.
//   والبرنامج بيسحب القياسات:  GET /api/reads  ·  DELETE /api/reads { keys }
//     POST /api/(p|f)/<id>/up        { check, k, o, n, of, mt, iv, ct } نتيجة طلب الدكتور (أ-٨):
//                                    ملف متشفّر على الموبايل بمفتاح جوّه الصفحة المتشفّرة —
//                                    الـ Worker مايقدرش يقراه. للطلبات المفتوحة بس، ٧ أيام.
//   والبرنامج بيسحب الملفات:  GET /api/ups (من غير المحتوى) · GET /api/ups/one?key= · DELETE /api/ups { keys }
//   تقييم الزيارة (أ-٦) — نفس صفحة التقييم ونفس الحركات اللي على Vercel وعلى موقع العيادة:
//     GET  /rate/?t=<code>           صفحة التقييم (RATE_PAGE تحت، معمولة من outside/survey)
//     GET  /api/survey?t=<code>      اسم العيادة ولوجوها والأسئلة
//     POST /api/survey               { t, answers } مرة واحدة لكل كود
//     POST /api/survey/sync          { action: push | pull | done } (Authorization: Bearer <UPLOAD_TOKEN>)
//     GET  /<kind>/<id>              الصفحة نفسها (عربي/إنجليزي)

export const VERSION = 'pp-20'

// صفحة التقييم (أ-٦) جوّه الملف ده نفسه، علشان الـ IT يلصق ملف واحد بس. ماتعدّلهاش
// بإيدك: بتتعمل من outside/survey بـ `node outside/site/build-rate.mjs`.
// <rate-page>
const RATE_PAGE = "<!doctype html>\n<html lang=\"ar\" dir=\"rtl\" data-theme=\"soft\" data-motion=\"fade\" data-corners=\"round\">\n<head>\n<meta charset=\"utf-8\">\n<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n<meta name=\"robots\" content=\"noindex, nofollow\">\n<meta name=\"referrer\" content=\"no-referrer\">\n<title>تقييم</title>\n<style>\n  :root { --brand:#12855f; --ink:#1b2733; --muted:#6c7a89; --line:#d8dde2; --soft:#f5f8fa; --card:#fff; --bg:#eef1f4; --bad:#b43b35; --bad-soft:#fdecea; --r:22px; --rb:12px; }\n  @media (prefers-color-scheme: dark) {\n    :root { --ink:#e6edf3; --muted:#93a3b1; --line:#2b3644; --soft:#0f151c; --card:#171e28; --bg:#0f151c; --bad:#ef9a93; --bad-soft:#442221; }\n  }\n  * { box-sizing:border-box; }\n  body { margin:0; padding:0 0 28px; background:var(--bg); color:var(--ink); font-family:system-ui,\"Segoe UI\",Tahoma,sans-serif;\n         background-image:linear-gradient(180deg, color-mix(in srgb, var(--brand) 22%, var(--bg)) 0, var(--bg) 260px); background-repeat:no-repeat; min-height:100vh; }\n  .fb { max-width:520px; margin:0 auto; padding:0 14px; }\n  /* The clinic: its logo on a white tile, its name, the part of it the visit was in. */\n  .band { text-align:center; padding:26px 8px 18px; }\n  .band .logo { width:84px; height:84px; margin:0 auto; border-radius:var(--r); background:#fff; display:grid; place-items:center;\n                box-shadow:0 8px 24px color-mix(in srgb, var(--brand) 30%, transparent); overflow:hidden; }\n  .band .logo img { width:100%; height:100%; object-fit:contain; padding:8px; box-sizing:border-box; }\n  .band .logo .mark { width:100%; height:100%; display:grid; place-items:center; background:var(--brand); color:#fff; font-size:2rem; font-weight:800; }\n  .band .name { margin:12px 0 4px; font-size:1.15rem; font-weight:800; letter-spacing:.2px; }\n  .band .unit { display:inline-block; font-size:.8rem; color:var(--brand); background:color-mix(in srgb, var(--brand) 12%, var(--card));\n                border:1px solid color-mix(in srgb, var(--brand) 30%, transparent); border-radius:999px; padding:2px 12px; }\n  .card { background:var(--card); border-radius:var(--r); box-shadow:0 14px 44px rgba(0,0,0,.10); padding:22px 20px 18px; }\n  .head h1 { margin:0 0 14px; font-size:1.05rem; font-weight:600; color:var(--muted); text-align:center; line-height:1.6; }\n  .prog { height:5px; background:var(--soft); border-radius:999px; overflow:hidden; margin-bottom:12px; }\n  .prog span { display:block; height:100%; width:0; background:var(--brand); transition:width .3s ease; }\n  .count { color:var(--muted); font-size:.8rem; margin-bottom:6px; }\n  /* «طريقة الحركة»: how each question comes in. */\n  [data-motion=\"fade\"] .q, [data-motion=\"fade\"] .thanks { animation:qin .28s ease-out; }\n  [data-motion=\"slide\"] .q, [data-motion=\"slide\"] .thanks { animation:qslide .34s cubic-bezier(.2,.8,.2,1); }\n  [dir=\"rtl\"][data-motion=\"slide\"] .q, [dir=\"rtl\"][data-motion=\"slide\"] .thanks { animation-name:qslide-rtl; }\n  [data-motion=\"pop\"] .q, [data-motion=\"pop\"] .thanks { animation:qpop .38s cubic-bezier(.34,1.56,.64,1); }\n  [data-motion=\"pop\"] .stars button.on, [data-motion=\"pop\"] .nps button.on, [data-motion=\"pop\"] .choices button.on { animation:tap .3s ease-out; }\n  [data-motion=\"pop\"] .band .logo { animation:qpop .5s cubic-bezier(.34,1.56,.64,1) both; }\n  [data-motion=\"none\"] .q, [data-motion=\"none\"] .thanks, [data-motion=\"none\"] .band .logo { animation:none; }\n  @keyframes qin { from { opacity:0; transform:translateY(6px); } }\n  @keyframes qslide { from { opacity:0; transform:translateX(28px); } }\n  @keyframes qslide-rtl { from { opacity:0; transform:translateX(-28px); } }\n  @keyframes qpop { from { opacity:0; transform:scale(.9); } }\n  @keyframes tap { 50% { transform:scale(1.18); } }\n  @media (prefers-reduced-motion: reduce) { *, *::before { animation:none !important; transition:none !important; } }\n  .qlab { display:block; font-weight:700; font-size:1.05rem; line-height:1.5; margin-bottom:12px; }\n  .stars { display:flex; flex-direction:row-reverse; justify-content:center; gap:4px; direction:ltr; }\n  .stars button { border:0; background:none; font-size:2.4rem; line-height:1; color:#d8dde2; cursor:pointer; padding:0 2px; }\n  .stars button.on { color:#f5b301; }\n  .nps { display:grid; grid-template-columns:repeat(6,1fr); gap:6px; direction:ltr; }\n  .nps button { border:1.5px solid var(--line); background:var(--card); color:var(--ink); border-radius:calc(var(--rb) - 2px); padding:9px 0; font-weight:700; cursor:pointer; }\n  .nps button.on { background:var(--brand); border-color:var(--brand); color:#fff; }\n  .ends { display:flex; justify-content:space-between; color:var(--muted); font-size:.75rem; margin-top:5px; }\n  .choices { display:grid; gap:8px; }\n  .choices.yn { grid-template-columns:1fr 1fr; }\n  .choices button { border:1.5px solid var(--line); background:var(--card); color:var(--ink); border-radius:var(--rb); padding:12px 14px; text-align:start; font-size:.98rem; cursor:pointer; }\n  .choices.yn button { text-align:center; font-weight:700; }\n  .choices button.on { border-color:var(--brand); background:color-mix(in srgb, var(--brand) 12%, var(--card)); font-weight:600; }\n  .why { margin-top:12px; font-size:.88rem; }\n  .why summary { cursor:pointer; color:var(--muted); }\n  .chips { display:flex; flex-wrap:wrap; gap:6px; margin-top:8px; }\n  .chips button { border:1px solid var(--line); background:var(--card); color:var(--ink); border-radius:999px; padding:5px 12px; cursor:pointer; }\n  .chips button.on { border-color:var(--bad); background:var(--bad-soft); color:var(--bad); }\n  textarea { width:100%; min-height:100px; border:1.5px solid var(--line); border-radius:var(--rb); padding:11px; font:inherit; background:var(--card); color:var(--ink); resize:vertical; }\n  .nav { display:flex; gap:8px; margin-top:18px; }\n  .nav button { flex:1; border:0; border-radius:var(--rb); padding:13px; font-size:1rem; font-weight:700; cursor:pointer; background:var(--brand); color:#fff; }\n  .nav button.back { flex:0 0 auto; padding-inline:18px; background:var(--card); color:var(--muted); border:1px solid var(--line); }\n  .note { text-align:center; color:var(--muted); font-size:.78rem; margin-top:14px; }\n  .publish { margin-top:10px; font-size:.88rem; }\n  .publish label { display:flex; gap:8px; align-items:flex-start; cursor:pointer; }\n  .publish input[type=text] { width:100%; box-sizing:border-box; margin-top:6px; border:1.5px solid var(--line); border-radius:10px; padding:8px 10px; font:inherit; background:var(--card); color:var(--ink); }\n  .publish .note { text-align:start; margin-top:4px; }\n  .thanks { text-align:center; line-height:1.8; }\n  .thanks h2 { margin:8px 0 4px; }\n  .care { background:var(--bad-soft); color:var(--bad); border-radius:var(--rb); padding:10px 12px; margin:12px 0; }\n  .review-box { margin:6px 0 10px; }\n  .review-ask { margin:4px 0; color:var(--muted, #6c7a89); font-size:.92rem; }\n  .review { display:inline-block; margin:10px 0; padding:10px 16px; border:1.5px solid var(--brand); border-radius:var(--rb); color:var(--brand); font-weight:700; text-decoration:none; }\n  :focus-visible { outline:2px solid var(--brand); outline-offset:2px; }\n\n  /* «الزوايا» */\n  [data-corners=\"medium\"] { --r:14px; --rb:9px; }\n  [data-corners=\"square\"] { --r:4px; --rb:3px; }\n\n  /* «القالب» — soft is the page above: a wash of the clinic's colour, the logo on a white tile. */\n  /* رسمي: a solid band in the clinic's colour, the logo inside it, a white page. */\n  [data-theme=\"formal\"] body { background-image:none; }\n  [data-theme=\"formal\"] .band { background:var(--brand); color:#fff; margin:0 -14px 18px; padding:24px 14px 26px; }\n  [data-theme=\"formal\"] .band .logo { box-shadow:none; width:72px; height:72px; }\n  [data-theme=\"formal\"] .band .logo .mark { background:#fff; color:var(--brand); }\n  [data-theme=\"formal\"] .band .unit { color:#fff; background:rgba(255,255,255,.16); border-color:rgba(255,255,255,.35); }\n  [data-theme=\"formal\"] .card { box-shadow:0 1px 3px rgba(0,0,0,.08); border:1px solid var(--line); }\n  [data-theme=\"formal\"] .head h1 { text-align:start; }\n  /* بسيط: no colour behind the page — the logo beside the name, a card with a line round it. */\n  [data-theme=\"plain\"] body { background:var(--card); background-image:none; }\n  [data-theme=\"plain\"] .band { display:flex; align-items:center; gap:12px; text-align:start; padding:20px 2px 14px; border-bottom:1px solid var(--line); margin-bottom:16px; }\n  [data-theme=\"plain\"] .band .logo { width:52px; height:52px; margin:0; box-shadow:none; border:1px solid var(--line); flex:0 0 auto; }\n  [data-theme=\"plain\"] .band .name { margin:0; }\n  [data-theme=\"plain\"] .band .unit { margin-inline-start:auto; white-space:nowrap; }\n  [data-theme=\"plain\"] .card { box-shadow:none; border:1px solid var(--line); }\n  /* مرح للأطفال: bubbles in the clinic's colour, rounder, bigger stars. */\n  [data-theme=\"playful\"] body { background-color:color-mix(in srgb, var(--brand) 9%, var(--bg));\n    background-image:radial-gradient(circle at 8% 12%, color-mix(in srgb, var(--brand) 26%, transparent) 0 34px, transparent 35px),\n      radial-gradient(circle at 92% 8%, rgba(255,196,64,.45) 0 22px, transparent 23px),\n      radial-gradient(circle at 85% 42%, color-mix(in srgb, var(--brand) 18%, transparent) 0 16px, transparent 17px),\n      radial-gradient(circle at 6% 70%, rgba(255,120,150,.25) 0 26px, transparent 27px),\n      radial-gradient(circle at 95% 88%, color-mix(in srgb, var(--brand) 22%, transparent) 0 40px, transparent 41px);\n    background-attachment:fixed; }\n  [data-theme=\"playful\"] { --r:30px; --rb:18px; }\n  [data-theme=\"playful\"][data-corners=\"medium\"] { --r:18px; --rb:12px; }\n  [data-theme=\"playful\"][data-corners=\"square\"] { --r:6px; --rb:4px; }\n  [data-theme=\"playful\"] .band .logo { border-radius:50%; border:4px solid #fff; box-shadow:0 0 0 4px color-mix(in srgb, var(--brand) 35%, transparent), 0 10px 24px rgba(0,0,0,.12); }\n  [data-theme=\"playful\"] .stars button { font-size:2.9rem; }\n  [data-theme=\"playful\"] .nav button { border-radius:999px; }\n  [data-theme=\"playful\"] .prog { height:9px; }\n  [data-theme=\"playful\"] .prog span { background:linear-gradient(90deg, var(--brand), #ffc440); }\n  @media (prefers-color-scheme: dark) {\n    [data-theme=\"plain\"] body { background:var(--bg); }\n  }\n</style>\n</head>\n<body>\n<main class=\"fb\" id=\"app\" aria-live=\"polite\">\n  <div class=\"card\" style=\"margin-top:26px;text-align:center;color:#6c7a89\">…</div>\n</main>\n<script>\n// The family's page: one question at a time, following the answers.\n//\n// The rules are the clinic program's own (app/utils/survey_flow.py): start\n// at the first question that is not a branch; after each, a jump written\n// for that answer's group, else the next question that is not a branch. The\n// program walks them again when it collects the answers, and keeps only\n// what lies on the path — so this page cannot add anything the rules refuse.\n//\n// Everything shown is text: no answer, name or label is ever put in as HTML.\n(function () {\n  'use strict';\n  var app = document.getElementById('app');\n  var token = (new URLSearchParams(location.search).get('t') || '').trim();\n  var FIELD = { doctor: 'doctor_rating', service: 'service_rating',\n                finance: 'finance_rating', nps: 'nps', comment: 'comment' };\n  // «شكل الصفحة», chosen in the program (survey_outside.LOOKS): only a name\n  // the page knows is put on it; anything else is the first, the page as it was.\n  var LOOKS = { theme: ['soft', 'formal', 'plain', 'playful'],\n                motion: ['fade', 'slide', 'pop', 'none'],\n                corners: ['round', 'medium', 'square'] };\n  // The program's own preview (/messages/survey/preview): the clinic's\n  // questions put in the page, nothing fetched and nothing sent.\n  var PREVIEW = window.SURVEY_PREVIEW || null;\n  function dress(brand) {\n    var root = document.documentElement;\n    Object.keys(LOOKS).forEach(function (k) {\n      root.setAttribute('data-' + k, LOOKS[k].indexOf(brand[k]) !== -1 ? brand[k] : LOOKS[k][0]);\n    });\n    if (brand.colour && /^#[0-9a-fA-F]{6}$/.test(brand.colour)) root.style.setProperty('--brand', brand.colour);\n  }\n\n  function el(tag, attrs, kids) {\n    var node = document.createElement(tag);\n    Object.keys(attrs || {}).forEach(function (k) {\n      if (k === 'text') node.textContent = attrs[k];\n      else if (k === 'on') Object.keys(attrs.on).forEach(function (e) { node.addEventListener(e, attrs.on[e]); });\n      else node.setAttribute(k, attrs[k]);\n    });\n    (kids || []).forEach(function (kid) { if (kid) node.appendChild(kid); });\n    return node;\n  }\n\n  function message(text) {\n    app.textContent = '';\n    app.appendChild(el('div', { class: 'card', style: 'margin-top:26px' }, [el('p', { class: 'thanks', text: text })]));\n  }\n\n  // ------------------------------------------------------------- the rules\n  function bucket(kind, v) {\n    if (v === undefined || v === null || v === '') return null;\n    var n = parseInt(v, 10);\n    if (kind === 'stars') return n <= 2 ? 'low' : (n === 3 ? 'mid' : 'high');\n    if (kind === 'nps') return n <= 6 ? 'low' : (n <= 8 ? 'mid' : 'high');\n    if (kind === 'yesno') return (v === 'yes' || v === 'no') ? v : null;\n    if (kind === 'single') return String(v).charAt(0) === 'o' ? v : null;\n    return null;\n  }\n  function after(steps, i) { var j = i + 1; while (j < steps.length && steps[j].branch_only) j++; return j < steps.length ? j : -1; }\n  function next(steps, i, answers) {\n    var s = steps[i], to = (s.jumps || {})[bucket(s.kind, answers[s.key])];\n    if (to === 'end') return -1;\n    if (to) for (var n = i + 1; n < steps.length; n++) if (steps[n].key === to) return n;\n    return after(steps, i);\n  }\n\n  // ------------------------------------------------------------- the page\n  // The clinic at the top — its logo on a white tile, its name, the unit —\n  // and under it a card that holds the question.\n  function band(brand, survey) {\n    var logo = brand.logo && /^data:image\\/(png|jpe?g|webp|gif);base64,/.test(brand.logo)\n      ? el('img', { src: brand.logo, alt: brand.name || '' })\n      : el('div', { class: 'mark', text: (brand.name || '★').trim().charAt(0) });\n    return el('div', { class: 'band' }, [\n      el('div', { class: 'logo' }, [logo]),\n      brand.name ? el('div', { class: 'name', text: brand.name }) : null,\n      survey.unit ? el('span', { class: 'unit', text: survey.unit }) : null]);\n  }\n  function page(brand, survey, kids) {\n    app.textContent = '';\n    app.appendChild(band(brand, survey));\n    app.appendChild(el('div', { class: 'card' }, kids));\n  }\n  function head(brand, survey) {\n    return el('div', { class: 'head' }, [survey.intro ? el('h1', { text: survey.intro }) : null]);\n  }\n\n  function run(brand, survey) {\n    var L = survey.labels || {};\n    var steps = survey.steps || [];\n    var answers = {}, concerns = [], pub = { ok: false, name: '' };\n    dress(brand);\n    document.title = brand.name || document.title;\n    if (survey.dir) document.documentElement.dir = survey.dir;\n    if (survey.lang) document.documentElement.lang = survey.lang;\n    var trail = [after(steps, -1)];\n    if (trail[0] === -1) return message(L.missing || '');\n\n    function ahead(i) { var k = 0; while (i !== -1 && k < steps.length) { k++; i = next(steps, i, answers); } return k; }\n\n    function choose(key, value, auto) {\n      answers[key] = value; draw();\n      if (auto) setTimeout(forward, 260);\n    }\n\n    function body(s) {\n      var v = answers[s.key];\n      if (s.kind === 'stars') {\n        return el('div', { class: 'stars' }, [5, 4, 3, 2, 1].map(function (n) {\n          return el('button', { type: 'button', class: v >= n ? 'on' : '', 'aria-label': n + '/5', text: '★',\n            on: { click: function () { choose(s.key, n, !(s.concerns && s.concerns.length)); } } });\n        }));\n      }\n      if (s.kind === 'nps') {\n        var grid = el('div', { class: 'nps' }, Array.from({ length: 11 }, function (_, n) {\n          return el('button', { type: 'button', class: v === n ? 'on' : '', text: String(n),\n            on: { click: function () { choose(s.key, n, true); } } });\n        }));\n        return el('div', {}, [grid, el('div', { class: 'ends' }, [el('span', { text: L.nps_low || '' }), el('span', { text: L.nps_high || '' })])]);\n      }\n      if (s.kind === 'yesno') {\n        return el('div', { class: 'choices yn' }, [['yes', L.yes], ['no', L.no]].map(function (p) {\n          return el('button', { type: 'button', class: v === p[0] ? 'on' : '', text: p[1] || p[0],\n            on: { click: function () { choose(s.key, p[0], true); } } });\n        }));\n      }\n      if (s.kind === 'single' || s.kind === 'multi') {\n        return el('div', { class: 'choices' }, (s.options || []).map(function (o, n) {\n          var code = 'o' + n, picked = s.kind === 'multi' ? (v || []).indexOf(code) !== -1 : v === code;\n          return el('button', { type: 'button', class: picked ? 'on' : '', text: o,\n            on: { click: function () {\n              if (s.kind === 'single') return choose(s.key, code, true);\n              var list = (answers[s.key] || []).slice(), at = list.indexOf(code);\n              if (at === -1) list.push(code); else list.splice(at, 1);\n              choose(s.key, list, false);\n            } } });\n        }));\n      }\n      var box = el('textarea', { maxlength: '2000', dir: 'auto' });\n      box.value = v || '';\n      box.addEventListener('input', function () { answers[s.key] = box.value; });\n      if (!(s.builtin && s.key === 'comment') || !L.publish_ok) return box;\n      // «انشروا رأيي على موقع العيادة» — the program judges it again, and\n      // shows nothing until somebody at the clinic also presses «اعرضه».\n      var tick = el('input', { type: 'checkbox' });\n      tick.checked = pub.ok;\n      tick.addEventListener('change', function () { pub.ok = tick.checked; });\n      var who = el('input', { type: 'text', maxlength: '30', dir: 'auto', placeholder: L.publish_name_ph || '' });\n      who.value = pub.name;\n      who.addEventListener('input', function () { pub.name = who.value; });\n      return el('div', {}, [box, el('div', { class: 'publish' }, [\n        el('label', {}, [tick, el('span', { text: ' ' + L.publish_ok })]), who,\n        el('p', { class: 'note', text: L.publish_hint || '' })])]);\n    }\n\n    function why(s) {\n      if (!s.concerns || !s.concerns.length) return null;\n      var d = el('details', { class: 'why' }, [el('summary', { text: L.why_q || '' }),\n        el('div', { class: 'chips' }, s.concerns.map(function (c) {\n          return el('button', { type: 'button', class: concerns.indexOf(c.value) !== -1 ? 'on' : '', text: c.label,\n            on: { click: function () {\n              var at = concerns.indexOf(c.value);\n              if (at === -1) concerns.push(c.value); else concerns.splice(at, 1);\n              draw(true);\n            } } });\n        }))]);\n      if (s.concerns.some(function (c) { return concerns.indexOf(c.value) !== -1; })) d.open = true;\n      return d;\n    }\n\n    function draw(keepOpen) {\n      var cur = trail[trail.length - 1], s = steps[cur];\n      var total = trail.length - 1 + ahead(cur);\n      var bar = el('span'); bar.style.width = Math.round((trail.length - 1) * 100 / Math.max(total, 1)) + '%';\n      var last = next(steps, cur, answers) === -1;\n      page(brand, survey, [\n        head(brand, survey),\n        el('div', { class: 'prog' }, [bar]),\n        el('div', { class: 'count', text: trail.length + ' / ' + total }),\n        el('div', { class: 'q' }, [el('label', { class: 'qlab', text: s.label }), body(s), why(s)]),\n        el('div', { class: 'nav' }, [\n          trail.length > 1 ? el('button', { type: 'button', class: 'back', text: L.back || '←',\n            on: { click: function () { trail.pop(); draw(); } } }) : null,\n          el('button', { type: 'button', text: last ? (L.send || '✓') : (L.next || '→'), on: { click: forward } })]),\n        el('p', { class: 'note', text: L.privacy || '' })]);\n    }\n\n    function forward() {\n      var n = next(steps, trail[trail.length - 1], answers);\n      if (n === -1) return send();\n      trail.push(n); draw();\n    }\n\n    function send() {\n      // Only the questions on the path go.\n      var out = {}, asked = {};\n      trail.forEach(function (i) { asked[steps[i].key] = true; });\n      steps.forEach(function (s) {\n        if (!asked[s.key] || answers[s.key] === undefined || answers[s.key] === '') return;\n        var field = s.builtin ? FIELD[s.key] : 'a_' + s.key;\n        if (field) out[field] = answers[s.key];\n      });\n      out.concern = concerns.filter(function (c) { return asked[c.split(':')[0]]; });\n      if (asked.comment && pub.ok && out.comment) { out.publish_ok = '1'; out.publish_name = pub.name; }\n      if (PREVIEW) return thanks();\n      message(L.sending || '…');\n      fetch('/api/survey', { method: 'POST', headers: { 'Content-Type': 'application/json' },\n        body: JSON.stringify({ t: token, answers: out }) })\n        .then(function (r) { return r.json(); })\n        .then(function (r) { if (r && r.ok) thanks(); else message(L.failed || ''); })\n        .catch(function () { message(L.failed || ''); });\n    }\n\n    function thanks() {\n      var low = ['doctor', 'service', 'finance'].some(function (k) { return answers[k] !== undefined && answers[k] <= 2; });\n      var box = el('div', { class: 'thanks' }, [\n        el('h2', { text: L.thanks_title || '' }),\n        el('p', { text: brand.thanks || '' }),\n        el('strong', { text: brand.name || '' })]);\n      if (low) box.appendChild(el('div', { class: 'care', text: (L.care || '').replace('{clinic}', brand.name || '') }));\n      // Google's review rules forbid asking only the happy families, so the\n      // button is there for everyone; what the family wrote is copied as it\n      // taps, to paste straight into Google's box.\n      if (brand.review_url && /^https?:\\/\\//.test(brand.review_url)) {\n        var said = typeof answers.comment === 'string' ? answers.comment.trim() : '';\n        var copied = el('p', { class: 'review-ask', text: L.review_copied || '' });\n        copied.hidden = true;\n        box.appendChild(el('div', { class: 'review-box' }, [\n          L.review_ask ? el('p', { class: 'review-ask', text: L.review_ask }) : null,\n          el('a', { class: 'review', href: brand.review_url, target: '_blank', rel: 'noopener',\n            text: '★ ' + ((said && L.review_copy) || L.review || ''),\n            on: { click: function () {\n              if (!said || !navigator.clipboard || !navigator.clipboard.writeText) return;\n              navigator.clipboard.writeText(said).then(function () { copied.hidden = false; }, function () {});\n            } } }),\n          said ? copied : null]));\n      }\n      page(brand, { unit: survey.unit }, [box]);\n    }\n\n    draw();\n  }\n\n  if (PREVIEW) return run(PREVIEW.brand || {}, PREVIEW.survey || {});\n  if (!/^[A-Za-z0-9_-]{8,64}$/.test(token)) return message('✕');\n  fetch('/api/survey?t=' + encodeURIComponent(token))\n    .then(function (r) { return r.json(); })\n    .then(function (r) {\n      if (!r || !r.ok) return message('✕');\n      var L = (r.survey && r.survey.labels) || {};\n      if (r.done) return message(L.already || '✓');\n      run(r.brand || {}, r.survey || {});\n    })\n    .catch(function () { message('…'); });\n\n})();\n</script>\n</body>\n</html>\n"
// </rate-page>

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
const REQ_TYPES = ['cert', 'vrep', 'med', 'appt', 'vax']
const MAX_REQS = 6
const REQ_TTL = 86400 * 30
// قياسات الأهل (أ-١١): الأنواع، والمدى اللي الصفحة بتقبله (غلطة كتابة، مش حكم طبي —
// نفس app/utils/parents_readings.RANGE)، وكام واحد.
// أ-١٦: قراية السكر المكتوبة بالوقت (صايم/قبل الغدا/قبل العشا/قبل النوم/بالليل) بالـ mg/dL —
// نفس app/utils/parents_readings.SUGAR و SUGAR_RANGE.
const SUGAR_TYPES = ['gf', 'gl', 'gd', 'gb', 'gn']
// أ-١٧: يوميات النوبات — عددها في اليوم، وأطول واحدة بالدقايق، ودوا الإنقاذ (علامة = 1).
// نفس app/utils/parents_readings.SEIZURE و SEIZURE_RANGE.
const SEIZURE_TYPES = ['zc', 'zm', 'zr']
const READ_TYPES = ['w', 'h', 'hc', 'sp', ...SUGAR_TYPES, ...SEIZURE_TYPES]
const READ_RANGE = { w: [0.3, 200], h: [25, 220], hc: [18, 70], sp: [50, 100], gf: [20, 600], gl: [20, 600], gd: [20, 600], gb: [20, 600], gn: [20, 600], zc: [1, 30], zm: [0.1, 120], zr: [1, 1] }
// أ-١٢: علامات طفل القلب — أكواد لوح القلب (sym_*) بس، وبحد أقصى.
const SX_RE = /^sym_[a-z_]{2,30}$/
const SX_MAX = 12
const MAX_READS = 12
const READS_A_DAY = 4
const READ_DAYS = 60
// نتايج الطلبات (أ-٨): صورة أو PDF، متشفّرة. الحجم بعد التشفير، وكام ملف.
const UP_TYPES = ['image/jpeg', 'image/png', 'application/pdf']
const MAX_UP_B64 = Math.ceil((3 * 1024 * 1024 + 16) / 3) * 4
const MAX_UPS = 24
const UPS_A_DAY = 24
const MAX_UP_PAGES = 8
const UP_TTL = 86400 * 7
// «اسأل الدكتور» (أ-١٣): السؤال متشفّر على الموبايل ومابيتقريش هنا. لحد ٥٠٠ حرف
// (UTF-8 لحد ٤ بايت للحرف) + ١٦ بايت التشفير، وكام سؤال مستني للصفحة، وكام في اليوم.
const MAX_ASK_B64 = Math.ceil((500 * 4 + 16) / 3) * 4
const MAX_ASKS = 3
const ASKS_A_DAY = 3
const ASK_TTL = 86400 * 7
// تقييم الزيارة (أ-٦): نفس الحدود ونفس الخانات بتاعة outside/site/worker.js.
const SURVEY_TOKEN = /^[A-Za-z0-9_-]{8,64}$/
const SURVEY_FIELD = /^(doctor_rating|service_rating|finance_rating|nps|comment|publish_ok|publish_name|concern|a_q[0-9]{1,4})$/
const MAX_SURVEY_BODY = 20000
const MAX_SURVEYS = 200
const MAX_SURVEY_DAYS = 60
const MAX_SYNC_BODY = 4 * 1024 * 1024
// «احفظ على الموبايل» (أ-١٥): عدّادات من غير أي بيانات شخصية.
const STATS = ['install', 'app', 'bio']

const SEC_HEADERS = {
  'Cache-Control': 'no-store',
  'X-Robots-Tag': 'noindex, nofollow',
  'Referrer-Policy': 'no-referrer',
  'X-Content-Type-Options': 'nosniff',
}
const PAGE_HEADERS = {
  ...SEC_HEADERS,
  'Content-Security-Policy': "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: 'self'; connect-src 'self'; frame-src 'self' about:; manifest-src 'self'; worker-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
  'X-Frame-Options': 'DENY',
}

// Cloudflare's free plan gives the whole account 1,000 KV «list» calls a day,
// shared with the clinic's other Workers, and the program asks every few
// minutes. So a queue is listed only when something was put in it since it
// was last seen empty: a put marks it (`dirty:<q>`), an empty listing notes
// when (`empty:<q>`). KV can take up to a minute to show a new key
// everywhere, so a mark within SETTLE_MS of the last empty listing still
// lists. Two reads instead of a list; reads are 100,000 a day.
const SETTLE_MS = 60000

async function markQueue(ns, q) {
  // Same key twice in a second is refused by KV; that mark is just as fresh.
  try { await ns.put('dirty:' + q, String(Date.now())); } catch (e) { /* see above */ }
}

async function listQueue(ns, q, opts) {
  if (!opts.cursor) {
    const [m, e] = await Promise.all([ns.get('dirty:' + q), ns.get('empty:' + q)])
    if (e && Number(m || 0) <= Number(e) - SETTLE_MS) return { keys: [], list_complete: true }
  }
  const started = Date.now()
  const l = await ns.list(opts)
  if (!opts.cursor && !l.keys.length) {
    try { await ns.put('empty:' + q, String(started)); } catch (e) { /* noted a second ago */ }
  }
  return l
}

function json(obj, status = 200) {
  return new Response(JSON.stringify(obj), { status, headers: { 'Content-Type': 'application/json; charset=utf-8', ...SEC_HEADERS } })
}
function html(body, status = 200) {
  return new Response(body, { status, headers: { 'Content-Type': 'text/html; charset=utf-8', ...PAGE_HEADERS } })
}

// The page itself. Its night logo may be a picture on the clinic's own website
// (SITE_LOGO_DARK): that one address, and nothing else, is let in for pictures.
function viewerPage(env) {
  let origin = ''
  try { const u = new URL(String((env && env.SITE_LOGO_DARK) || '')); if (u.protocol === 'https:') origin = u.origin } catch (e) {}
  if (!origin) return html(VIEWER)
  const csp = PAGE_HEADERS['Content-Security-Policy'].replace("img-src data: 'self'", "img-src data: 'self' " + origin)
  return new Response(VIEWER, { headers: { 'Content-Type': 'text/html; charset=utf-8', ...PAGE_HEADERS, 'Content-Security-Policy': csp } })
}

// مقارنة المفتاح في وقت ثابت.
// The clinic's website (pp-20): its address and the links under the clinic's
// name, from the program's brand, else from the Worker's own settings
// SITE_HOME (https://…), SITE_LINKS (JSON: [{ar, en, href}]) and SITE_HOURS
// (JSON: {ar: [lines], en: [lines]}), SITE_DOCTOR (JSON: {ar, en, title_ar,
// title_en}) and SITE_LOGO_DARK (the night logo, https). Links only https.
function withSite(raw, env) {
  let b = {}
  try { b = JSON.parse(raw || '{}') || {} } catch (e) { b = {} }
  if (!b || typeof b !== 'object' || Array.isArray(b)) b = {}
  const https = v => typeof v === 'string' && /^https:\/\/[^\s"'<>]+$/.test(v)
  if (!https(b.site) && https((env && env.SITE_HOME) || '')) b.site = env.SITE_HOME
  if (!Array.isArray(b.links) && env && env.SITE_LINKS) {
    try { const l = JSON.parse(env.SITE_LINKS); if (Array.isArray(l)) b.links = l } catch (e) {}
  }
  if (!(Array.isArray(b.hours) && b.hours.length) && env && env.SITE_HOURS) {
    try {
      const h = JSON.parse(env.SITE_HOURS)
      const lines = v => Array.isArray(v) ? v.filter(x => typeof x === 'string').slice(0, 14).map(x => x.slice(0, 80)) : []
      if (h && lines(h.ar).length) { b.hours = lines(h.ar); b.hours_en = lines(h.en) }
    } catch (e) {}
  }
  if (!(b.doctor && typeof b.doctor === 'object') && env && env.SITE_DOCTOR) {
    try { const d = JSON.parse(env.SITE_DOCTOR); if (d && typeof d === 'object') b.doctor = d } catch (e) {}
  }
  if (b.doctor && typeof b.doctor === 'object') {
    const c = v => typeof v === 'string' ? v.slice(0, 120) : ''
    b.doctor = { ar: c(b.doctor.ar), en: c(b.doctor.en), title_ar: c(b.doctor.title_ar), title_en: c(b.doctor.title_en) }
  }
  if (!b.logo_dark && env && https(env.SITE_LOGO_DARK || '')) b.logo_dark = env.SITE_LOGO_DARK
  if (b.logo_dark && !/^data:image\/(png|jpeg|webp|gif);base64,/.test(b.logo_dark) && !https(b.logo_dark)) delete b.logo_dark
  if (Array.isArray(b.links)) b.links = b.links.filter(x => x && https(x.href) && (x.ar || x.en)).slice(0, 8)
    .map(x => ({ ar: String(x.ar || x.en).slice(0, 40), en: String(x.en || x.ar).slice(0, 40), href: x.href }))
  // الإعلانات (من البرنامج، ولحد ما البرنامج يبعتها: SITE_ADS). الشعارات صورة جوه الملف
  // أو من نفس موقع العيادة بس، لأن الصفحة مابتسمحش بصور من أي مكان تاني.
  if (!Array.isArray(b.ads) && env && env.SITE_ADS) {
    try { const a = JSON.parse(env.SITE_ADS); if (Array.isArray(a)) b.ads = a } catch (e) {}
  }
  if (Array.isArray(b.ads)) b.ads = cleanAds(b.ads, siteOrigin(env))
  // «أعلن معنا» (زي برنامج التطعيمات: ads_rent)، ومدة كل إعلان بالثواني.
  if (b.ads_rent === undefined && env && env.SITE_ADS_RENT) { try { b.ads_rent = JSON.parse(env.SITE_ADS_RENT) } catch (e) {} }
  if (b.ads_rent && typeof b.ads_rent === 'object') b.ads_rent = { ar: String(b.ads_rent.ar || '').slice(0, 120), en: String(b.ads_rent.en || b.ads_rent.ar || '').slice(0, 120) }
  else delete b.ads_rent
  b.ads_secs = Math.max(3, Math.min(30, parseInt(b.ads_secs, 10) || 6))
  return JSON.stringify(b)
}

function siteOrigin(env) {
  try { const u = new URL(String((env && env.SITE_LOGO_DARK) || '')); if (u.protocol === 'https:') return u.origin } catch (e) {}
  return ''
}
const AD_ID = /^[a-z0-9-]{1,24}$/
function cleanAds(list, origin) {
  const c = (v, n) => typeof v === 'string' ? v.slice(0, n) : ''
  const pic = v => typeof v === 'string' && (/^data:image\/(png|jpeg|webp|gif|svg\+xml);base64,[A-Za-z0-9+/=]+$/.test(v) || (origin && v.startsWith(origin + '/') && /^https:\/\/[^\s"'<>]+$/.test(v)))
  const go = v => typeof v === 'string' && /^https:\/\/[^\s"'<>]+$/.test(v) ? v : ''
  const seen = new Set()
  // نفس شكل إعلانات برنامج التطعيمات (pub_ads: by، ar، en، link، phone، from، to، logo) أو الشكل الطويل.
  const today = new Date().toISOString().slice(0, 10)
  return list.map(a => a && typeof a === 'object' ? { ...a, id: String(a.id == null ? '' : a.id), text_ar: a.text_ar || a.ar, text_en: a.text_en || a.en,
    tag_ar: a.tag_ar || a.by, tag_en: a.tag_en || a.by, href: a.href || a.link, logos: Array.isArray(a.logos) ? a.logos : (a.logo ? [a.logo] : []) } : null)
    .filter(a => a && AD_ID.test(a.id) && (a.text_ar || a.text_en) && !(a.to && String(a.to) < today) && !(a.from && String(a.from) > today) && !seen.has(a.id) && seen.add(a.id)).slice(0, 6).map(a => ({
    id: a.id, tag_ar: c(a.tag_ar, 30), tag_en: c(a.tag_en, 30), text_ar: c(a.text_ar || a.text_en, 160), text_en: c(a.text_en || a.text_ar, 160),
    btn_ar: c(a.btn_ar, 30), btn_en: c(a.btn_en, 30), href: go(a.href),
    phone: typeof a.phone === 'string' ? a.phone.replace(/[^0-9]/g, '').slice(0, 15) : '',
    logos: a.logos.filter(pic).slice(0, 4)
  }))
}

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
  const reads = [...new Set((Array.isArray(b.reads) ? b.reads : []).filter(x => READ_TYPES.includes(x) || x === 'sx'))]
  const ups = [...new Set((Array.isArray(b.ups) ? b.ups : []).filter(x => typeof x === 'string' && /^[0-9a-f]{16}$/.test(x)))].slice(0, 40)
  // أ-١٣: رموز الأطفال اللي خانة السؤال مفتوحة لهم دلوقتي.
  const qa = [...new Set((Array.isArray(b.qa) ? b.qa : []).filter(x => typeof x === 'string' && /^[0-9a-f]{16}$/.test(x)))].slice(0, 40)
  // §3-ي: الصفحة اللي العيادة بتاخد فيها فلوس أونلاين بس هي اللي تقبل «دفعت».
  const pay = b.pay === 1 || b.pay === true ? 1 : 0
  // كود واتساب لأول مرة على أي موبايل (إعداد العيادة في البرنامج، مقفول افتراضيًا):
  // gate 'wa' بيطلب الكود، وsend بيقول للصفحة مين بيبعته (البرنامج لوحده، أو السكرتارية).
  const gate = b.gate === 'wa' ? 'wa' : ''
  const send = b.send === 'desk' ? 'desk' : 'auto'
  return { v: 1, mode: b.mode, salt: b.salt, it, nonce: b.nonce, ct: b.ct, wraps, exp, hint, asks, reads, ups, qa, pay, gate, send }
}

// ---- كود واتساب لأول مرة على موبايل جديد ----
// الـ Worker مايعرفش أي رقم تليفون: بيعمل الكود ويسيبه للبرنامج يسحبه (GET /api/codes)
// ويبعته على رقم ولي الأمر اللي عنده. والموبايل اللي دخل الكود صح بياخد علامة (dv:)
// لحد ما الصفحة تخلص، والبرنامج يقدر يمسح علامات كل الموبايلات (POST /api/devclear).
const CODE_TTL = 600, CODE_TRIES = 5, CODES_PER_HOUR = 4
async function sha256hex(x) {
  const d = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(x))
  return [...new Uint8Array(d)].map(v => v.toString(16).padStart(2, '0')).join('')
}
// اسم عشوائي قوي (مش Math.random) للطلبات المستنية.
function rid() { return [...crypto.getRandomValues(new Uint8Array(8))].map(x => x.toString(16).padStart(2, '0')).join('') }
function devToken(b) { return b && typeof b.dev === 'string' && /^[A-Za-z0-9_-]{43}$/.test(b.dev) ? b.dev : '' }
async function devOk(env, K, id, rec, b) {
  if (rec.gate !== 'wa') return true
  const tk = devToken(b)
  return !!(tk && await env.CERTS.get('dv:' + K + ':' + id + ':' + await sha256hex(tk)))
}
async function issueCode(env, K, id, now) {
  const ok = 'o:' + K + ':' + id, hk = 'oh:' + K + ':' + id
  const cur = JSON.parse(await env.CERTS.get(ok) || 'null')
  if (cur && now - cur.at < 60) return { sent: 1 }
  const n = parseInt(await env.CERTS.get(hk) || '0', 10)
  if (n >= CODES_PER_HOUR) return { many: 1 }
  // من غير ميل: أي رقم فوق أكبر مضاعف لمليون بيترمي ويتسحب غيره.
  const LIM = Math.floor(0x100000000 / 1000000) * 1000000
  let r
  do { r = crypto.getRandomValues(new Uint32Array(1))[0] } while (r >= LIM)
  const code = String(r % 1000000).padStart(6, '0')
  await env.CERTS.put(ok, JSON.stringify({ h: await sha256hex(id + ':' + code), at: now, tries: 0 }), { expirationTtl: CODE_TTL })
  await env.CERTS.put('oq:' + K + ':' + id + ':' + now.toString(36), JSON.stringify({ code, at: now }), { expirationTtl: CODE_TTL })
  await env.CERTS.put(hk, String(n + 1), { expirationTtl: 3600 })
  await markQueue(env.CERTS, 'oq')
  return { sent: 1 }
}

// سؤال زي ما الصفحة بعتته (أ-١٣): لطفل خانته مفتوحة، ومتشفّر في الحدود. أي حاجة تانية ← null.
export function cleanAsk(b, open) {
  if (!b || typeof b !== 'object') return null
  const k = typeof b.k === 'string' && /^[0-9a-f]{16}$/.test(b.k) ? b.k : ''
  if (!k || !(open || []).includes(k)) return null
  if (typeof b.iv !== 'string' || b64len(b.iv) !== 12) return null
  if (typeof b.ct !== 'string' || !b.ct || b.ct.length > MAX_ASK_B64 || !B64.test(b.ct) || b64len(b.ct) < 17) return null
  return { k, iv: b.iv, ct: b.ct }
}

// قياس من البيت زي ما الصفحة بعتته: الأنواع اللي العيادة طالباها بس، ورقم جوّه المدى،
// ويوم مش في المستقبل ومش أقدم من READ_DAYS. أي حاجة تانية ← null.
export function cleanReading(b, asked, now) {
  if (!b || typeof b !== 'object') return null
  const d = typeof b.d === 'string' && /^[0-9]{4}-[0-9]{2}-[0-9]{2}$/.test(b.d) ? b.d : ''
  const t = d ? Date.parse(d + 'T00:00:00Z') / 1000 : NaN
  if (!Number.isFinite(t) || t > now + 86400 * 2 || t < now - 86400 * (READ_DAYS + 1)) return null
  const out = { d }
  let any = false
  for (const k of READ_TYPES) {
    if (b[k] === undefined || b[k] === null || b[k] === '') continue
    if (!(asked || []).includes(k)) return null
    const v = Number(b[k])
    if (!Number.isFinite(v) || v < READ_RANGE[k][0] || v > READ_RANGE[k][1]) return null
    out[k] = Math.round(v * 100) / 100
    any = true
  }
  // أ-١٢: العلامات اللي الأهل علّموها — من غير أرقام، أكواد بس.
  if (Array.isArray(b.sx) && b.sx.length) {
    if (!(asked || []).includes('sx')) return null
    const sx = [...new Set(b.sx.filter(c => typeof c === 'string' && SX_RE.test(c)))].slice(0, SX_MAX)
    if (sx.length !== new Set(b.sx).size) return null
    out.sx = sx
    any = true
  }
  return any ? out : null
}

// ملف نتيجة زي ما الصفحة بعتته (أ-٨): لطلب مفتوح من اللي الصفحة شايلاهم، بنوع معروف،
// وحجم في الحدود. المحتوى متشفّر ومابيتقريش هنا. أي حاجة تانية ← null.
export function cleanUpload(b, open) {
  if (!b || typeof b !== 'object') return null
  const o = typeof b.o === 'string' && /^[0-9a-f]{16}$/.test(b.o) ? b.o : ''
  if (!o || !(open || []).includes(o)) return null
  if (!UP_TYPES.includes(b.mt)) return null
  if (typeof b.iv !== 'string' || b64len(b.iv) !== 12) return null
  if (typeof b.ct !== 'string' || !b.ct || b.ct.length > MAX_UP_B64 || !B64.test(b.ct)) return null
  const n = Number(b.n), of = Number(b.of)
  if (!Number.isInteger(n) || !Number.isInteger(of) || n < 1 || of < n || of > MAX_UP_PAGES) return null
  return { o, mt: b.mt, iv: b.iv, ct: b.ct, n, of }
}

// الإجابات زي ما الصفحة بعتتها، بالخانات اللي الصفحة بتعرفها بس — والبرنامج
// بيحكم عليها تاني بقواعده (survey_flow.save) قبل ما ياخد منها حاجة.
export function cleanAnswers(raw) {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return null
  const out = {}
  for (const [key, value] of Object.entries(raw)) {
    if (!SURVEY_FIELD.test(key)) continue
    const list = Array.isArray(value) ? value : [value]
    const kept = list.filter(v => typeof v === 'string' || typeof v === 'number')
      .map(v => String(v).slice(0, 2000)).slice(0, 20)
    if (kept.length) out[key] = kept
  }
  return out
}

async function readBody(req, max) {
  const body = await req.text()
  if (body.length > max) return null
  try { return JSON.parse(body) } catch (e) { return null }
}

async function liveSurvey(env, t) {
  const raw = await env.CERTS.get('sv:' + t)
  if (!raw) return null
  const row = JSON.parse(raw)
  return new Date(row.expires_at) < new Date() ? null : row
}

// الاستبيان بعد الزيارة على صفحة الأهل — الكود العشوائي بتاع الاستبيان بس،
// من غير اسم ولا رقم. الرد بيستنى في rt:<code> لحد ما البرنامج يسحبه ويمسحه.
async function survey(req, env, p) {
  if (p === '/api/survey' && req.method === 'GET') {
    const t = new URL(req.url).searchParams.get('t') || ''
    const row = SURVEY_TOKEN.test(t) ? await liveSurvey(env, t) : null
    if (!row) return json({ ok: false }, 404)
    const brand = await env.CERTS.get('survey_brand')
    return json({ ok: true, done: !!(await env.CERTS.get('rt:' + t)),
                  brand: brand ? JSON.parse(brand) : {}, survey: row.config })
  }
  if (p === '/api/survey' && req.method === 'POST') {
    const b = await readBody(req, MAX_SURVEY_BODY)
    const t = b ? String(b.t || '') : ''
    const answers = b ? cleanAnswers(b.answers) : null
    if (!SURVEY_TOKEN.test(t) || !answers) return json({ ok: false }, 400)
    const row = await liveSurvey(env, t)
    if (!row) return json({ ok: false }, 404)
    // رد واحد لكل كود.
    if (await env.CERTS.get('rt:' + t)) return json({ ok: true, already: true })
    const left = Math.max(60, Math.floor((new Date(row.expires_at) - Date.now()) / 1000))
    await env.CERTS.put('rt:' + t, JSON.stringify({ token: t, payload: answers,
      submitted_at: new Date().toISOString() }), { expirationTtl: left })
    await markQueue(env.CERTS, 'rt')
    return json({ ok: true })
  }
  if (p === '/api/survey/sync' && req.method === 'POST') {
    if (!authed(req, env)) return json({ ok: false }, 401)
    const b = await readBody(req, MAX_SYNC_BODY)
    const body = (b && typeof b === 'object' && !Array.isArray(b)) ? b : {}
    if (body.action === 'push') {
      if (body.brand && typeof body.brand === 'object') await env.CERTS.put('survey_brand', JSON.stringify(body.brand))
      const pushed = []
      for (const s of (Array.isArray(body.surveys) ? body.surveys : []).slice(0, MAX_SURVEYS)) {
        if (!s || !SURVEY_TOKEN.test(String(s.token || '')) || !s.config || typeof s.config !== 'object') continue
        const days = Math.min(Math.max(parseInt(s.days, 10) || 30, 1), MAX_SURVEY_DAYS)
        await env.CERTS.put('sv:' + s.token, JSON.stringify({ config: s.config,
          expires_at: new Date(Date.now() + days * 86400000).toISOString() }), { expirationTtl: days * 86400 })
        pushed.push(String(s.token))
      }
      return json({ ok: true, pushed })
    }
    if (body.action === 'pull') {
      const listed = await listQueue(env.CERTS, 'rt', { prefix: 'rt:' })
      const answers = []
      for (const k of listed.keys.slice(0, 500)) {
        const v = await env.CERTS.get(k.name)
        if (v) answers.push(JSON.parse(v))
      }
      answers.sort((a, b) => (a.submitted_at < b.submitted_at ? -1 : 1))
      return json({ ok: true, answers })
    }
    if (body.action === 'done') {
      const tokens = (Array.isArray(body.tokens) ? body.tokens : []).map(String)
        .filter(t => SURVEY_TOKEN.test(t)).slice(0, 500)
      // الاستبيان بيتمسح، وردّه معاه.
      for (const t of tokens) { await env.CERTS.delete('sv:' + t); await env.CERTS.delete('rt:' + t) }
      return json({ ok: true, deleted: tokens.length })
    }
    return json({ ok: false }, 400)
  }
  return null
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
          const l = await listQueue(env.CERTS, 'q', { prefix: 'q:', cursor })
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
    if (p === '/api/codes') {
      // أكواد واتساب المستنية: البرنامج بيسحبها ويبعت كل كود لرقم ولي الأمر اللي عنده للصفحة دي،
      // وبعدين يمسحها. الكود بيخلص بعد ١٠ دقايق لوحده.
      if (!authed(req, env)) return json({ error: 'unauthorized' }, 401)
      if (req.method === 'GET') {
        const out = []
        let cursor
        for (let i = 0; i < 5; i++) {
          const l = await listQueue(env.CERTS, 'oq', { prefix: 'oq:', cursor })
          for (const k of l.keys) {
            const v = await env.CERTS.get(k.name)
            const [, kind, id] = k.name.split(':')
            if (v) out.push({ key: k.name, kind, id, ...JSON.parse(v) })
          }
          if (l.list_complete) break
          cursor = l.cursor
        }
        return json({ ok: true, codes: out })
      }
      if (req.method === 'DELETE') {
        const b = await req.json().catch(() => ({}))
        const keys = (Array.isArray(b && b.keys) ? b.keys : []).filter(k => typeof k === 'string' && k.startsWith('oq:')).slice(0, 500)
        for (const k of keys) await env.CERTS.delete(k)
        return json({ ok: true, deleted: keys.length })
      }
    }
    if (p === '/api/devclear' && req.method === 'POST') {
      // «امسح الموبايلات»: كل موبايل دخل الصفحة دي لازم يدخل كود جديد (مثلًا لما ولي الأمر المحدد يتغيّر).
      if (!authed(req, env)) return json({ error: 'unauthorized' }, 401)
      const b = await req.json().catch(() => ({}))
      if (!KINDS.includes(b.kind) || !ID_RE.test(String(b.id || ''))) return json({ error: 'bad id' }, 400)
      let n = 0, cursor
      for (let i = 0; i < 10; i++) {
        const l = await env.CERTS.list({ prefix: 'dv:' + b.kind + ':' + b.id + ':', cursor })
        for (const k of l.keys) { await env.CERTS.delete(k.name); n++ }
        if (l.list_complete) break
        cursor = l.cursor
      }
      return json({ ok: true, cleared: n })
    }
    if (p === '/api/reads') {
      if (!authed(req, env)) return json({ error: 'unauthorized' }, 401)
      if (req.method === 'GET') {
        const out = []
        let cursor
        for (let i = 0; i < 10; i++) {
          const l = await listQueue(env.CERTS, 'hm', { prefix: 'hm:', cursor })
          for (const k of l.keys) {
            const v = await env.CERTS.get(k.name)
            const [, kind, id] = k.name.split(':')
            if (v) out.push({ key: k.name, kind, id, ...JSON.parse(v) })
          }
          if (l.list_complete) break
          cursor = l.cursor
        }
        return json({ ok: true, reads: out })
      }
      if (req.method === 'DELETE') {
        const b = await req.json().catch(() => ({}))
        const keys = (Array.isArray(b && b.keys) ? b.keys : []).filter(k => typeof k === 'string' && k.startsWith('hm:')).slice(0, 500)
        for (const k of keys) await env.CERTS.delete(k)
        return json({ ok: true, deleted: keys.length })
      }
    }
    if (p === '/api/asks') {
      if (!authed(req, env)) return json({ error: 'unauthorized' }, 401)
      if (req.method === 'GET') {
        const out = []
        let cursor
        for (let i = 0; i < 10; i++) {
          const l = await listQueue(env.CERTS, 'ak', { prefix: 'ak:', cursor })
          for (const k of l.keys) {
            const v = await env.CERTS.get(k.name)
            const [, kind, id] = k.name.split(':')
            if (v) out.push({ key: k.name, kind, id, ...JSON.parse(v) })
          }
          if (l.list_complete) break
          cursor = l.cursor
        }
        return json({ ok: true, asks: out })
      }
      if (req.method === 'DELETE') {
        const b = await req.json().catch(() => ({}))
        const keys = (Array.isArray(b && b.keys) ? b.keys : []).filter(k => typeof k === 'string' && k.startsWith('ak:')).slice(0, 500)
        for (const k of keys) await env.CERTS.delete(k)
        return json({ ok: true, deleted: keys.length })
      }
    }
    if (p === '/api/ups') {
      if (!authed(req, env)) return json({ error: 'unauthorized' }, 401)
      if (req.method === 'GET') {
        // القايمة بس، من غير المحتوى — كل ملف بيتسحب لوحده من /api/ups/one.
        const out = []
        let cursor
        for (let i = 0; i < 10; i++) {
          const l = await listQueue(env.CERTS, 'up', { prefix: 'up:', cursor })
          for (const k of l.keys) {
            const [, kind, id] = k.name.split(':')
            out.push({ key: k.name, kind, id, ...(k.metadata || {}) })
          }
          if (l.list_complete) break
          cursor = l.cursor
        }
        return json({ ok: true, ups: out })
      }
      if (req.method === 'DELETE') {
        const b = await req.json().catch(() => ({}))
        const keys = (Array.isArray(b && b.keys) ? b.keys : []).filter(k => typeof k === 'string' && k.startsWith('up:')).slice(0, 500)
        for (const k of keys) await env.CERTS.delete(k)
        return json({ ok: true, deleted: keys.length })
      }
    }
    if (p === '/api/ups/one' && req.method === 'GET') {
      if (!authed(req, env)) return json({ error: 'unauthorized' }, 401)
      const key = url.searchParams.get('key') || ''
      if (!key.startsWith('up:')) return json({ error: 'bad key' }, 400)
      const v = await env.CERTS.get(key)
      if (!v) return json({ error: 'gone' }, 404)
      return json({ ok: true, ...JSON.parse(v) })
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
      return new Response(withSite(await env.CERTS.get('brand'), env), {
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

    // ── تقييم الزيارة (أ-٦) ──
    if ((p === '/rate' || p === '/rate/') && req.method === 'GET') return html(RATE_PAGE)
    if (p === '/api/survey' || p === '/api/survey/sync') {
      const answered = await survey(req, env, p)
      if (answered) return answered
    }

    // ── من موبايل الأهل ──
    if (p === '/icon.png') {
      const b = JSON.parse(await env.CERTS.get('brand') || '{}')
      // الأيقونة المربعة على أبيض لو العيادة حفظتها (أ-١٥)، وإلا اللوجو زي ما هو.
      const mm = String(b.icon || b.logo || '').match(/^data:(image\/(?:png|jpeg|webp|gif));base64,([A-Za-z0-9+/=]+)$/)
      if (!mm) return new Response('', { status: 404 })
      const bin = Uint8Array.from(atob(mm[2]), c => c.charCodeAt(0))
      return new Response(bin, { headers: { 'Content-Type': mm[1], 'Cache-Control': 'public, max-age=86400', 'X-Content-Type-Options': 'nosniff' } })
    }
    // ── احفظ على الموبايل (أ-١٥) ──
    // Service worker بيعدّي كل طلب للشبكة زي ما هو: مابيخزّنش أي حاجة، بس
    // أندرويد محتاجه علشان يعرض «تثبيت».
    if (p === '/sw.js') {
      return new Response("self.addEventListener('install', e => self.skipWaiting());\n" +
        "self.addEventListener('activate', e => e.waitUntil(self.clients.claim()));\n" +
        "self.addEventListener('fetch', () => {});\n", { headers: {
          'Content-Type': 'application/javascript; charset=utf-8', 'Cache-Control': 'no-cache',
          'Service-Worker-Allowed': '/', 'X-Content-Type-Options': 'nosniff' } })
    }
    if ((m = p.match(/^\/([a-z]+)\/([^/]+)\/app\.webmanifest$/)) && (m[1] === 'p' || m[1] === 'f')) {
      if (!ID_RE.test(m[2])) return json({ error: 'bad id' }, 400)
      const b = JSON.parse(await env.CERTS.get('brand') || '{}')
      const en = url.searchParams.get('l') === 'en'
      const name = String((en ? b.name_en : b.name) || b.name || b.name_en || 'PediaPro').slice(0, 60)
      const short = String((en ? b.short_en : b.short) || b.short || name).slice(0, 20)
      const base = '/' + m[1] + '/' + m[2]
      // من غير المفتاح: هو في الجزء اللي بعد # ومابيوصلش هنا أبداً. الصفحة
      // بتلاقيه في الموبايل نفسه لما تتفتح من الأيقونة.
      return new Response(JSON.stringify({
        id: base, name, short_name: short, start_url: base + '?app=1', scope: base,
        display: 'standalone', lang: en ? 'en' : 'ar', dir: en ? 'ltr' : 'rtl',
        background_color: '#ffffff', theme_color: /^#[0-9a-fA-F]{6}$/.test(b.color || '') ? b.color : '#0f4c6b',
        icons: [{ src: '/icon.png', sizes: b.icon ? '384x384' : 'any', type: b.icon ? 'image/png' : 'image/*', purpose: 'any' }],
      }), { headers: { 'Content-Type': 'application/manifest+json; charset=utf-8', 'Cache-Control': 'public, max-age=300', 'X-Content-Type-Options': 'nosniff' } })
    }
    if (p === '/api/adstat' && req.method === 'POST') {
      // مشاهدة إعلان أو ضغطة عليه: مرة في اليوم لكل صفحة ولكل إعلان، ومن غير أي حاجة عن الأسرة.
      const b = await req.json().catch(() => null)
      if (!b || !['view', 'click', 'contact'].includes(b.e) || !KINDS.includes(b.k) || !ID_RE.test(String(b.i || ''))) return json({ error: 'bad body' }, 400)
      const a = b.e === 'contact' ? 'contact' : String(b.a || '')
      if (a !== 'contact') {
        const ads = JSON.parse(withSite(await env.CERTS.get('brand'), env)).ads || []
        if (!ads.some(x => x.id === a)) return json({ error: 'no ad' }, 404)
      }
      if (!await env.CERTS.get(b.k + ':' + b.i)) return json({ error: 'gone' }, 404)
      const dk = 'ad1:' + a + ':' + b.e + ':' + b.k + ':' + b.i + ':' + new Date().toISOString().slice(0, 10)
      if (await env.CERTS.get(dk)) return json({ ok: true, again: true })
      await env.CERTS.put(dk, '1', { expirationTtl: 86400 * 2 })
      const ev = 'ad:' + a + ':' + b.e
      await env.CERTS.put('st:' + ev, String(parseInt(await env.CERTS.get('st:' + ev) || '0', 10) + 1))
      await appBreak(env, ev, req, b.m)
      return json({ ok: true })
    }
    if (p === '/api/appstat' && req.method === 'POST') {
      const b = await req.json().catch(() => null)
      if (!b || !STATS.includes(b.e) || !KINDS.includes(b.k) || !ID_RE.test(String(b.i || ''))) return json({ error: 'bad body' }, 400)
      if (!await env.CERTS.get(b.k + ':' + b.i)) return json({ error: 'gone' }, 404)
      // مرة في اليوم لكل صفحة ولكل حدث: علشان محدش يخلّص كتابات الـ KV بتاعة اليوم.
      const dk = 'sd:' + b.e + ':' + b.k + ':' + b.i + ':' + new Date().toISOString().slice(0, 10)
      if (await env.CERTS.get(dk)) return json({ ok: true, again: true })
      await env.CERTS.put(dk, '1', { expirationTtl: 86400 * 2 })
      const sk = 'st:' + b.e
      await env.CERTS.put(sk, String(parseInt(await env.CERTS.get(sk) || '0', 10) + 1))
      await appBreak(env, b.e, req, b.m)
      return json({ ok: true })
    }
    if (p === '/api/appstats' && req.method === 'GET') {
      if (!authed(req, env)) return json({ error: 'unauthorized' }, 401)
      const out = {}
      for (const e of STATS) out[e] = parseInt(await env.CERTS.get('st:' + e) || '0', 10)
      const by = {}
      for (const e of STATS) { try { const x = JSON.parse(await env.CERTS.get('sx:' + e) || 'null'); if (x) by[e] = x } catch (er) {} }
      // الإعلانات: مشاهدات وضغطات كل إعلان، و«أعلن معنا»، بنفس التفاصيل (المكان ونوع الموبايل).
      const ads = {}
      const ids = (JSON.parse(withSite(await env.CERTS.get('brand'), env)).ads || []).map(x => x.id).concat(['contact'])
      for (const a of ids) {
        const row = {}
        for (const e of (a === 'contact' ? ['contact'] : ['view', 'click'])) {
          const ev = 'ad:' + a + ':' + e
          row[e] = parseInt(await env.CERTS.get('st:' + ev) || '0', 10)
          try { const x = JSON.parse(await env.CERTS.get('sx:' + ev) || 'null'); if (x) row[e + '_by'] = x } catch (er) {}
        }
        ads[a] = row
      }
      return json({ ok: true, ...out, by, ads })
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
      if (!(await devOk(env, K, id, rec, b))) {
        const c = await issueCode(env, K, id, now)
        return json({ error: 'need', need: 'wa', send: rec.send, many: c.many ? 1 : 0 }, 403)
      }
      if (!b.again) await stat(env, K, id, req, b, rec.exp, true)
      return json({ ct: rec.ct, nonce: rec.nonce, w: wrap.w, exp: rec.exp })
    }
    if ((m = p.match(/^\/api\/([a-z]+)\/([^/]+)\/code$/)) && KINDS.includes(m[1]) && req.method === 'POST') {
      // الكود اللي وصل على واتساب: بنفس الـ check اللي فتح الصفحة، وبعده الموبايل ده بياخد علامة.
      const K = m[1], id = m[2]
      if (!ID_RE.test(id)) return json({ error: 'bad id' }, 400)
      // نفس العدّادين بتوع فتح الصفحة (ربع الساعة واليوم): أي تاريخ ميلاد غلط من أي زرار بيتحسب.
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
      const ok = 'o:' + K + ':' + id
      const cur = JSON.parse(await env.CERTS.get(ok) || 'null')
      if (!cur) return json({ error: 'expired' }, 410)
      const code = typeof b.code === 'string' && /^[0-9]{6}$/.test(b.code) ? b.code : ''
      if (!code || await sha256hex(id + ':' + code) !== cur.h) {
        cur.tries = (cur.tries || 0) + 1
        if (cur.tries >= CODE_TRIES) await env.CERTS.delete(ok)
        else await env.CERTS.put(ok, JSON.stringify(cur), { expirationTtl: CODE_TTL })
        return json({ error: 'badcode', left: Math.max(0, CODE_TRIES - cur.tries) }, 401)
      }
      await env.CERTS.delete(ok)
      const tb = crypto.getRandomValues(new Uint8Array(32))
      const token = btoa(String.fromCharCode(...tb)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')
      const ttl = Math.max(120, Math.min(rec.exp - now, 86400 * 800))
      await env.CERTS.put('dv:' + K + ':' + id + ':' + await sha256hex(token), '1', { expirationTtl: ttl })
      return json({ ok: true, dev: token })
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
      if (!(await devOk(env, K, id, rec, b))) return json({ error: 'need', need: 'wa' }, 403)
      const t = b.t
      if (!REQ_TYPES.includes(t) || !(rec.asks || []).includes(t)) return json({ error: 'not offered' }, 400)
      const kid = typeof b.k === 'string' && /^[0-9a-f]{16}$/.test(b.k) ? b.k : ''
      if (K === 'f' && !kid) return json({ error: 'bad kid' }, 400)
      // أ-٩: a vaccine question names the vaccine — a number, nothing else.
      const vx = t === 'vax' ? (typeof b.v === 'number' || typeof b.v === 'string') && /^[0-9]{1,7}$/.test(String(b.v)) ? Number(b.v) : 0 : 0
      if (t === 'vax' && !vx) return json({ error: 'bad vaccine' }, 400)
      const l = await env.CERTS.list({ prefix: 'q:' + K + ':' + id + ':' })
      const waiting = []
      for (const k of l.keys) { const v = await env.CERTS.get(k.name); if (v) { const x = JSON.parse(v); if (x.t !== 'pay') waiting.push(x) } }
      if (waiting.some(x => x.t === t && (x.k || '') === kid && (x.v || 0) === vx)) return json({ ok: true, dup: 1 })
      if (waiting.length >= MAX_REQS) return json({ error: 'too_many' }, 429)
      const key = 'q:' + K + ':' + id + ':' + now.toString(36) + rid()
      const item = { t, k: kid, at: now }
      if (vx) item.v = vx
      await env.CERTS.put(key, JSON.stringify(item), { expirationTtl: REQ_TTL })
      await markQueue(env.CERTS, 'q')
      return json({ ok: true })
    }
    if ((m = p.match(/^\/api\/(p|f)\/([^/]+)\/pay$/)) && req.method === 'POST') {
      // §3-ي «دفعت»: نفس الـ check اللي فتح الصفحة. بيتخزن النوع والرمز والطريقة ورقم
      // العملية بس، ومستني حد في العيادة يبص في التطبيق ويأكد.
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
      if (!(await devOk(env, K, id, rec, b))) return json({ error: 'need', need: 'wa' }, 403)
      if (!rec.pay) return json({ error: 'not offered' }, 400)
      const kid = typeof b.k === 'string' && /^[0-9a-f]{16}$/.test(b.k) ? b.k : ''
      if (K === 'f' && !kid) return json({ error: 'bad kid' }, 400)
      const rq = typeof b.rq === 'string' && /^[0-9a-f]{12}$/.test(b.rq) ? b.rq : ''
      const mth = b.m === 'instapay' || b.m === 'wallet' ? b.m : ''
      const ref = typeof b.ref === 'string' ? b.ref.replace(/\s+/g, ' ').trim() : ''
      if (!rq || !mth) return json({ error: 'bad pay' }, 400)
      if (!/^[A-Za-z0-9 #._\/-]{3,40}$/.test(ref)) return json({ error: 'bad ref' }, 400)
      const l = await env.CERTS.list({ prefix: 'q:' + K + ':' + id + ':' })
      let pays = 0
      for (const k of l.keys) {
        const v = await env.CERTS.get(k.name); if (!v) continue
        const x = JSON.parse(v)
        if (x.t !== 'pay') continue
        if (x.rq === rq) await env.CERTS.delete(k.name)    // the newest number wins
        else pays++
      }
      if (pays >= MAX_REQS) return json({ error: 'too_many' }, 429)
      const key = 'q:' + K + ':' + id + ':' + now.toString(36) + rid()
      await env.CERTS.put(key, JSON.stringify({ t: 'pay', k: kid, rq, m: mth, ref, at: now }), { expirationTtl: REQ_TTL })
      await markQueue(env.CERTS, 'q')
      return json({ ok: true })
    }
    if ((m = p.match(/^\/api\/(p|f)\/([^/]+)\/read$/)) && req.method === 'POST') {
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
      if (!(await devOk(env, K, id, rec, b))) return json({ error: 'need', need: 'wa' }, 403)
      if (!(rec.reads || []).length) return json({ error: 'not offered' }, 400)
      const kid = typeof b.k === 'string' && /^[0-9a-f]{16}$/.test(b.k) ? b.k : ''
      if (K === 'f' && !kid) return json({ error: 'bad kid' }, 400)
      const r = cleanReading(b, rec.reads, now)
      if (!r) return json({ error: 'bad reading' }, 400)
      const l = await env.CERTS.list({ prefix: 'hm:' + K + ':' + id + ':' })
      if (l.keys.length >= MAX_READS) return json({ error: 'too_many' }, 429)
      const today = new Date(now * 1000).toISOString().slice(0, 10)
      const dayKey = 'hd:' + K + ':' + id + ':' + today
      const sentToday = parseInt(await env.CERTS.get(dayKey) || '0', 10)
      if (sentToday >= READS_A_DAY) return json({ error: 'too_many_today' }, 429)
      await env.CERTS.put(dayKey, String(sentToday + 1), { expirationTtl: 86400 * 2 })
      const key = 'hm:' + K + ':' + id + ':' + now.toString(36) + rid()
      await env.CERTS.put(key, JSON.stringify({ ...r, k: kid, at: now }), { expirationTtl: REQ_TTL })
      await markQueue(env.CERTS, 'hm')
      return json({ ok: true })
    }
    if ((m = p.match(/^\/api\/(p|f)\/([^/]+)\/ask$/)) && req.method === 'POST') {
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
      const text = await req.text()
      if (text.length > MAX_ASK_B64 + 1024) return json({ error: 'too big' }, 413)
      let b = {}
      try { b = JSON.parse(text) } catch (e) { b = {} }
      const check = b && typeof b.check === 'string' ? b.check : ''
      if (!(/^[0-9a-f]{64}$/.test(check) && rec.wraps.some(w => w.check === check))) {
        await env.CERTS.put(fk, String(fails + 1), { expirationTtl: LOCK_SECONDS })
        await env.CERTS.put(dk, String(dayFails + 1), { expirationTtl: 86400 * 2 })
        return json({ error: 'wrong' }, 401)
      }
      if (!(await devOk(env, K, id, rec, b))) return json({ error: 'need', need: 'wa' }, 403)
      if (!(rec.qa || []).length) return json({ error: 'not offered' }, 400)
      const q = cleanAsk(b, rec.qa)
      if (!q) return json({ error: 'bad question' }, 400)
      const l = await env.CERTS.list({ prefix: 'ak:' + K + ':' + id + ':' })
      if (l.keys.length >= MAX_ASKS) return json({ error: 'too_many' }, 429)
      // One waiting question a child: the clinic keeps the first and the page hides the box.
      for (const x of l.keys) {
        const v = await env.CERTS.get(x.name)
        if (v && JSON.parse(v).k === q.k) return json({ ok: true, dup: true })
      }
      const dayKey = 'akd:' + K + ':' + id + ':' + new Date(now * 1000).toISOString().slice(0, 10)
      const sentToday = parseInt(await env.CERTS.get(dayKey) || '0', 10)
      if (sentToday >= ASKS_A_DAY) return json({ error: 'too_many_today' }, 429)
      await env.CERTS.put(dayKey, String(sentToday + 1), { expirationTtl: 86400 * 2 })
      const key = 'ak:' + K + ':' + id + ':' + now.toString(36) + rid()
      await env.CERTS.put(key, JSON.stringify({ k: q.k, iv: q.iv, ct: q.ct, at: now }), { expirationTtl: ASK_TTL })
      await markQueue(env.CERTS, 'ak')
      return json({ ok: true })
    }
    if ((m = p.match(/^\/api\/(p|f)\/([^/]+)\/up$/)) && req.method === 'POST') {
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
      const text = await req.text()
      if (text.length > MAX_UP_B64 + 4096) return json({ error: 'too big' }, 413)
      let b = {}
      try { b = JSON.parse(text) } catch (e) { b = {} }
      const check = b && typeof b.check === 'string' ? b.check : ''
      if (!(/^[0-9a-f]{64}$/.test(check) && rec.wraps.some(w => w.check === check))) {
        await env.CERTS.put(fk, String(fails + 1), { expirationTtl: LOCK_SECONDS })
        await env.CERTS.put(dk, String(dayFails + 1), { expirationTtl: 86400 * 2 })
        return json({ error: 'wrong' }, 401)
      }
      if (!(await devOk(env, K, id, rec, b))) return json({ error: 'need', need: 'wa' }, 403)
      if (!(rec.ups || []).length) return json({ error: 'not offered' }, 400)
      const kid = typeof b.k === 'string' && /^[0-9a-f]{16}$/.test(b.k) ? b.k : ''
      if (K === 'f' && !kid) return json({ error: 'bad kid' }, 400)
      const u = cleanUpload(b, rec.ups)
      if (!u) return json({ error: 'bad file' }, 400)
      const l = await env.CERTS.list({ prefix: 'up:' + K + ':' + id + ':' })
      if (l.keys.length >= MAX_UPS) return json({ error: 'too_many' }, 429)
      const dayKey = 'ud:' + K + ':' + id + ':' + new Date(now * 1000).toISOString().slice(0, 10)
      const sentToday = parseInt(await env.CERTS.get(dayKey) || '0', 10)
      if (sentToday >= UPS_A_DAY) return json({ error: 'too_many_today' }, 429)
      await env.CERTS.put(dayKey, String(sentToday + 1), { expirationTtl: 86400 * 2 })
      const key = 'up:' + K + ':' + id + ':' + u.o + ':' + now.toString(36) + rid()
      // المحتوى في القيمة، والباقي في الـ metadata علشان القايمة تتسحب من غير ما الملفات تتقري.
      await env.CERTS.put(key, JSON.stringify({ mt: u.mt, iv: u.iv, ct: u.ct }), {
        expirationTtl: UP_TTL, metadata: { k: kid, o: u.o, n: u.n, of: u.of, mt: u.mt, at: now } })
      await markQueue(env.CERTS, 'up')
      return json({ ok: true })
    }
    if ((m = p.match(/^\/([a-z]+)\/([^/]+)$/)) && KINDS.includes(m[1]) && req.method === 'GET') {
      if (!ID_RE.test(m[2])) return html(PAGE_MSG('اللينك مش صحيح · This link is not valid'), 404)
      return viewerPage(env)
    }
    if (p === '/' || p === '') return viewerPage(env)
    return html(PAGE_MSG('الصفحة مش موجودة · Page not found'), 404)
  }
}

// عدادات الفتح لكل صفحة: العدد، والبلد والمدينة التقريبية (من Cloudflare)، والجهاز،
// واللغة، والقناة (?s=qr-cert / wa …)، وساعة اليوم. من غير IP ومن غير User-Agent كامل.
// صاحب العيادة، ٢٩ ديسمبر: «عايز اعرف كام واحد منزل الصفحة على موبايله ومنين
// وانواع الموبايلات والاماكن». Counts only, for all pages together: the
// approximate place (Cloudflare's country and city), the phone kind, its
// system, its browser and, when the browser tells it, its model; and the day.
function phoneOf(ua) {
  const dv = /iPad/i.test(ua) ? 'ipad' : /iPhone|iPod/i.test(ua) ? 'iphone' : /Android/i.test(ua) ? 'android' : /Mobile/i.test(ua) ? 'mobile' : 'computer'
  let os = 'other', m
  if ((m = /Android\s+(\d+)/i.exec(ua))) os = 'Android ' + m[1]
  else if ((m = /(?:iPhone|CPU) OS (\d+)/i.exec(ua))) os = 'iOS ' + m[1]
  else if (/Windows/i.test(ua)) os = 'Windows'
  else if (/Mac OS X/i.test(ua)) os = 'macOS'
  else if (/Linux/i.test(ua)) os = 'Linux'
  const br = /SamsungBrowser/i.test(ua) ? 'Samsung Internet' : /Edg\//i.test(ua) ? 'Edge' : /OPR\/|Opera/i.test(ua) ? 'Opera'
    : /Firefox|FxiOS/i.test(ua) ? 'Firefox' : /CriOS|Chrome\//i.test(ua) ? 'Chrome' : /Safari/i.test(ua) ? 'Safari' : 'other'
  return { dv, os, br }
}
async function appBreak(env, e, req, model) {
  try {
    const key = 'sx:' + e, s = JSON.parse(await env.CERTS.get(key) || '{}')
    const cf = req.cf || {}, ph = phoneOf(req.headers.get('User-Agent') || '')
    const inc = (f, k, max) => { if (!k) return; s[f] = s[f] || {}; if (!(k in s[f]) && Object.keys(s[f]).length >= (max || 60)) k = 'other'; s[f][k] = (s[f][k] || 0) + 1 }
    s.n = (s.n || 0) + 1
    if (!s.since) s.since = new Date().toISOString().slice(0, 10)
    inc('cc', cf.country || '?')
    inc('ci', cf.city ? cf.city + (cf.country ? ', ' + cf.country : '') : '?', 80)
    inc('dv', ph.dv); inc('os', ph.os); inc('br', ph.br)
    const md = typeof model === 'string' && /^[A-Za-z0-9 ._+\-]{2,32}$/.test(model.trim()) ? model.trim() : ''
    inc('md', md || (ph.dv === 'iphone' ? 'iPhone' : ph.dv === 'ipad' ? 'iPad' : '?'), 80)
    const day = new Date().toISOString().slice(0, 10)
    s.days = s.days || {}; s.days[day] = (s.days[day] || 0) + 1
    const keep = Object.keys(s.days).sort().slice(-90); s.days = Object.fromEntries(keep.map(d => [d, s.days[d]]))
    await env.CERTS.put(key, JSON.stringify(s))
  } catch (er) { /* the count is never worth an error */ }
}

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
      other: 'English', back_site: 'ارجع للموقع', site_s: 'الموقع', ad_tag: 'إعلان', offer_tag: 'عرض', close: 'إغلاق',
      snow_off: 'إيقاف التلج', snow_on: 'تشغيل التلج', occ_from: 'من أسرة ', ph: 'تليفون',
      occ_ramadan: 'رمضان كريم يا أبطال، وكل عام وأنتم بخير', occ_eidFitr: 'عيد سعيد! كل عام وأطفالنا في فرحة وصحة',
      occ_eidAdha: 'عيد أضحى مبارك! كل سنة وأطفالنا بصحة وسعادة', occ_newyear: 'عام سعيد! نتمنى لأطفالكم سنة جديدة مليئة بالصحة واللعب',
      t_p: '🔒 ملف طفلك', t_f: '🔒 ملف أولادك', t_c: '🔒 شهادة التطعيمات', t_rx: '🔒 الروشتة', t_r: '🔒 التقرير الطبي',
      lead: 'اكتب تاريخ ميلاد الطفل وآخر ٤ أرقام من موبايل حد من أهله المسجّل في العيادة.',
      lead_f: 'اكتب تاريخ ميلاد أي طفل من أولادك وآخر ٤ أرقام من موبايل حد من الأهل المسجّل في العيادة.',
      lead_dob: 'اكتب تاريخ ميلاد الطفل.', lead_code: 'اكتب الكود (٦ أرقام) اللي وصلك في رسالة العيادة.',
      dob: 'تاريخ الميلاد', dd: 'اليوم', mm: 'الشهر', yy: 'السنة', p4: 'آخر ٤ أرقام من الموبايل', code: 'الكود',
      reg: 'الأرقام المسجّلة:', r_father: 'الأب', r_mother: 'الأم', r_guardian: 'ولي الأمر', r_self: 'رقم الطفل', r_other: 'رقم مسجّل',
      go: 'افتح', opening: 'بنفتح… ممكن ياخد ثانيتين', remember: 'افتكرني على الموبايل ده', forget: 'انسى الموبايل ده',
      forget_bio: 'انسى الموبايل ده (والبصمة)', bio_open: '🔐 افتح بالبصمة', bio_fail: 'البصمة مافتحتش. اكتب البيانات زي العادي.',
      bio_ask: 'تفتح الصفحة دي المرة الجاية بالبصمة أو الوش؟', bio_on: '🔐 فعّل البصمة', bio_later: 'مش دلوقتي',
      bio_cant: 'الموبايل ده مايدعمش الفتح بالبصمة للصفحة. تقدر تعلّم «افتكرني» بدالها.',
      app_save: 'احفظوا الصفحة على الموبايل', app_ios1: 'اضغطوا زر المشاركة (المربع الذي يخرج منه سهم) في متصفح Safari.', app_ios2: 'اختاروا «إضافة إلى الشاشة الرئيسية».', app_ios3: 'اضغطوا «إضافة»: تظهر أيقونة العيادة مع تطبيقاتكم.',
      app_inapp: 'افتح الصفحة في Chrome الأول (⋮ ← افتح في المتصفح)، وبعدها احفظها.', app_inapp_ios: 'افتح الصفحة في Safari الأول (⋯ ← فتح في Safari)، وبعدها احفظها.',
      // The program's own credit and rights line (shell.html: copyright_notice), word for word.
      credit1: 'برنامج PediaPro · تطوير Eng. Mohamed Khafaga',
      credit2: '© 2026 Eng. Mohamed Khafaga · جميع الحقوق محفوظة · محمي بموجب القانون المصري رقم 82 لسنة 2002.',
      safe: 'الصفحة متشفّرة ومحدش يقدر يقراها غير بالبيانات دي، ومتاحة لفترة محدودة. بنعدّ مرات الفتح والبلد بشكل تقريبي من غير أي بيانات شخصية.',
      pick: 'اختار اليوم والشهر والسنة.', need4: 'اكتب آخر ٤ أرقام.', need6: 'الكود ٦ أرقام.',
      sv_title: 'احفظوا صفحة طفلكم على الموبايل', sv_hide: 'إخفاء', sv_show: 'إظهار',
      sv_why: 'لتفتحوها بلمسة واحدة من الشاشة الرئيسية، من غير البحث عن الروشتة أو الشهادة.',
      sv_and1: 'اضغطوا القائمة (⋮) أعلى متصفح Chrome.', sv_and2: 'اختاروا «تثبيت التطبيق» أو «إضافة إلى الشاشة الرئيسية».', sv_and3: 'اضغطوا «تثبيت»: تظهر أيقونة العيادة مع تطبيقاتكم.',
      sv_pc1: 'افتحوا الصفحة في متصفح Chrome أو Edge.', sv_pc2: 'اضغطوا زر التثبيت في شريط العنوان، أو القائمة (⋮) ثم «تثبيت».', sv_pc3: 'تظهر أيقونة العيادة على سطح المكتب.',
      ad_more: 'التفاصيل', ad_msg: 'السلام عليكم، أرغب في الإعلان على صفحة الأهل في {c}.',
      wa_code: 'الكود الذي وصلكم على واتساب', wa_go: 'تأكيد الكود',
      wa_sent: 'لحماية بيانات طفلكم، أرسلنا كودًا من ٦ أرقام على واتساب إلى رقم ولي الأمر المسجل. يُطلب الكود مرة واحدة على كل جهاز جديد.',
      wa_desk: 'لحماية بيانات طفلكم، سترسل العيادة كودًا من ٦ أرقام على واتساب إلى رقم ولي الأمر المسجل خلال مواعيد العمل. يُطلب الكود مرة واحدة على كل جهاز جديد.',
      wa_bad: n => 'الكود غير صحيح. المتبقي ' + n + ' محاولات.', wa_exp: 'انتهت صلاحية الكود. اضغطوا «افتح» مرة أخرى ليصلكم كود جديد.',
      wa_many: 'طُلبت أكواد كثيرة خلال ساعة. حاولوا مرة أخرى بعد قليل.',
      bad: 'البيانات مش مطابقة.', left: n => 'فاضل ' + n + ' محاولات.', many: n => 'محاولات كتير. جرّب تاني بعد ' + n + ' دقيقة.', day: 'محاولات كتير النهارده. جرّب بكرة أو كلّم العيادة.',
      gone: 'الصفحة دي مش متاحة دلوقتي — مدتها خلصت أو اتقفلت. كلّم العيادة.', badlink: 'اللينك ناقص. افتحه تاني من الرسالة أو امسح الكود.',
      fail: 'ماتفتحتش. جرّب تاني.', tamper: 'الصفحة دي فيها مشكلة. كلّم العيادة.',
      updated: d => 'آخر تحديث \u2066' + d + '\u2069', until: d => 'متاحة لحد ' + d, print: '⬇️ حفظ PDF / طباعة',
      home: 'افتح اللينك اللي وصلك من العيادة، أو امسح الكود (QR) المطبوع على الورقة.',
      ask_h: '📝 اطلب من العيادة', ask_sent: 'اتبعت ✅ — العيادة هتبلغك لما يجهز.', ask_dup: 'الطلب ده متبعت قبل كده ومستني.',
      hm_h: '📏 سجّل قياس من البيت', hm_note: 'القياس بيوصل للعيادة. لحد ما حد فيها يأكده بيظهر على المنحنى هنا بلون برتقالي كقياس مؤقت، ومابيدخلش ملف الطفل.',
      hm_day: 'يوم القياس', hm_send: 'ابعت القياس', hm_sent: 'اتبعت ✅ — هيظهر على المنحنى كقياس مؤقت لما يوصل العيادة، لحد ما تأكده.', hm_empty: 'اكتب رقم واحد على الأقل.',
      hm_bad: 'الرقم ده مش مظبوط. راجعه تاني.', hm_many: 'اتبعت قياسات كتير. كلّم العيادة أو جرّب بكرة.',
      hm_wait: 'مستني تأكيد العيادة', hm_ok: 'العيادة أكدته ✅', hm_no: 'العيادة ماأكدتهوش',
      hm_note_heart: 'القراءة بتوصل للعيادة، وحد فيها بيأكدها قبل ما تتكتب في ملف الطفل.', hm_sent_sugar: 'اتبعت ✅ — مستني تأكيد العيادة، والدكتور هيشوفه في الزيارة.', hm_sent_sz: 'اتسجّلت ✅ — مستنية تأكيد العيادة، والدكتور هيشوفها في الزيارة.', hm_note_sz: 'سجّلوا يوم النوبة، وعدد النوبات في اليوم ده، وأطول واحدة كانت كام دقيقة لو قستوها (أقل من دقيقة؟ اكتبوا 0.5)، ولو اديتوا دوا الإنقاذ. بتوصل للعيادة وحد فيها بيأكدها، والدكتور بيشوفها في الزيارة. ده مش للطوارئ: لو النوبة شغالة دلوقتي، اتصرفوا زي ما الدكتور قالكم.', hm_note_sugar: 'اكتبوا قراية جهاز السكر زي ما ظهرت، في خانة الوقت اللي اتقاست فيه، وسيبوا الباقي فاضي. القراية بتوصل للعيادة وحد فيها بيأكدها، والدكتور بيشوفها في الزيارة. ده مش للطوارئ: لو السكر واطي أو عالي وفيه أعراض اتصرفوا زي ما الدكتور قالكم وكلّموا العيادة.', hm_sx_warn: 'اتبعت ✅. لو العلامات دي بتحصل دلوقتي، شوفوا «كلّموا الدكتور على طول» فوق.',
      ask_many: 'فيه طلبات كتير مستنية. كلّم العيادة.', ask_fail: 'ماتبعتش. جرّب تاني.', ask_again: 'افتح الصفحة تاني وجرّب.',
      st_new: 'مستني', st_done: 'جاهز ✅', st_pick: 'استلمه من العيادة',
      pay_btn: '💳 ادفع أونلاين', pay_h: 'ادفع بإنستاباي أو محفظة', pay_amount: 'المبلغ: {n} ج.م',
      pay_insta: 'إنستاباي', pay_wallet: 'المحفظة', pay_to: 'باسم: {n}', pay_code: 'اكتب الكود ده في ملاحظة التحويل:',
      pay_copy: 'نسخ', pay_code_l: 'الكود', pay_copied: 'اتنسخ ✓', pay_how: 'دفعت بـ', pay_ref: 'رقم العملية',
      pay_ref_ph: 'الرقم اللي في رسالة التحويل', pay_send: 'دفعت، ابعت رقم العملية',
      pay_sent: 'اتبعت ✅ — العيادة هتتأكد إن الفلوس وصلت وهتظهر هنا.',
      pay_note: 'العيادة بتأكد الدفع بنفسها بعد ما تشوف الفلوس وصلت.',
      pay_wait: 'مستني تأكيد الدفع', pay_ok: 'اتدفع ✅', pay_no: 'التحويل ماوصلناش — ادفع تاني أو كلّمونا',
      pay_bad_ref: 'اكتب رقم العملية زي ما هو في الرسالة (حروف إنجليزي وأرقام).', pay_fail: 'ماتبعتش. جرّب تاني بعد شوية.',
      ask_sent_appt: 'اتبعت ✅ — الاستقبال هيكلمكم يأكد الميعاد.', st_booked: 'اتحجز ✅', st_call: 'كلّموا العيادة',
      vx_h: '💡 تطعيمات مناسبة لسن {n}', vx_note: 'ده اقتراح من العيادة حسب السن. القرار بعد ما تتكلموا مع الدكتور.', vx_ask: '💬 اسأل العيادة عن التطعيم ده', vx_brands: 'المتاح في العيادة:', vx_sent: 'اتبعت ✅ — حد من العيادة هيكلمكم.', vx_waiting: 'اتبعت — مستنيين نكلمكم', st_answered: 'اتردّ عليكم ✅',
      ch_note: ref => 'كل خط معناه نسبة الأطفال اللي في نفس السن وتحته: ٣٪ و١٥٪ و٥٠٪ (النص) و٨٥٪ و٩٧٪، حسب مرجع ' + ref + '. النقط هي قياسات طفلك في العيادة. لو عندك سؤال عن المنحنى اسأل الدكتور.',
      ch_corr: 'السن على المنحنى مصحّح، لأن الطفل اتولد قبل ميعاده.', ch_birth: 'النقطة الفاضية هي وزن الولادة.', ch_home: 'المربع قياس اتاخد في البيت والعيادة أكدته.',
      ch_tmp: 'المعيّن البرتقالي قياسك من البيت: مؤقت، لحد ما العيادة تأكده.',
      up_h: '📎 مطلوب للطفل', up_note: 'التحاليل والأشعة اللي الدكتور طلبها تتعمل برّه. صوّر النتيجة أو التقرير (أو ارفع PDF) وابعتها من هنا، وهتوصل للدكتور على الطلب نفسه.',
      up_btn: 'ارفع النتيجة', up_open: 'لسه', up_sent: 'مستنية الدكتور ⏳', up_seen: 'الدكتور شافها ✅',
      up_going: 'بيترفع {n} من {of}…', up_done: 'اترفعت ✅ — الدكتور هيشوفها.', up_bad: 'الملف ده مش صورة ولا PDF، أو أكبر من ٣ ميجا.', up_many: 'اترفع كتير النهارده. جرّب بكرة أو ابعتها للعيادة.', ch_tmp_t: 'مؤقت — مستني تأكيد العيادة',
      ch_m: 'السن بالشهور', ch_y: 'السن بالسنين', ch_reads: 'القراءات', ch_date: 'التاريخ', ch_val: 'القياس',
      qa_h: '💬 اسأل الدكتور', qa_warn: 'السؤال ده مش للطوارئ. لو الطفل تعبان دلوقتي كلّموا العيادة أو روحوا الطوارئ.',
      qa_ph: 'اكتب سؤالك للدكتور…', qa_send: 'ابعت السؤال', qa_empty: 'اكتب السؤال الأول.', qa_sent: 'اتبعت ✅ — الدكتور هيرد هنا في الصفحة.',
      qa_dup: 'سؤالك وصل قبل كده — الدكتور هيرد هنا.', qa_many: 'فيه أسئلة كتير مستنية — استنوا رد الدكتور الأول.',
      qa_you: 'سؤالكم:', qa_wait: 'مستني رد الدكتور ⏳', qa_doc: 'الدكتور', qa_see: 'الدكتور محتاج يشوف الطفل — كلّموا العيادة واحجزوا ميعاد.',
      qa_see_book: 'الدكتور محتاج يشوف الطفل — اطلبوا ميعاد من «اطلب من العيادة» تحت.',
      rate_h: '⭐ قيّم الزيارة', rate_btn: 'قيّم زيارة', rate_note: 'رأيك بيوصل للعيادة من غير اسمك على الصفحة دي.',
      hours: '🗓️ مواعيد العيادة', call: 'اتصل', wa: 'واتساب العيادة', map: 'افتح الخريطة', loc: 'ar-EG-u-nu-latn',
      // ط: «ابني محتاج إيه وإمتى؟» — the answer first, the rest folded.
      nx_h: 'الجرعة الجاية', nx_dose: (d, of) => 'الجرعة ' + d + ' من ' + of,
      ok_h: 'مفيش جرعات مستحقة دلوقتي', ok_s: 'هنفكّركم لما ميعاد أي جرعة يقرب.',
      late_h: '⏰ جرعات فات ميعادها — كلّمونا نحدد ميعاد', late_was: d => 'كان ' + d,
      later_h: '📅 جرعات جاية بعدها', gv_h: '✅ التطعيمات اللي خدها',
      gv_doses: 'جرعة', gv_vax: 'تطعيم', gv_years: 'سنة', gv_last: d => 'آخر جرعة ' + d,
      gv_n: n => n === 1 ? 'جرعة واحدة' : n === 2 ? 'جرعتين' : n <= 10 ? n + ' جرعات' : n + ' جرعة',
      rel: n => n === 0 ? 'النهارده' : n === 1 ? 'بكرة' : n === 2 ? 'بعد يومين' : n <= 10 ? 'بعد ' + n + ' أيام' : n < 60 ? 'بعد ' + n + ' يوم'
        : (m => m === 2 ? 'بعد شهرين تقريباً' : m <= 10 ? 'بعد ' + m + ' شهور تقريباً' : 'بعد ' + m + ' شهر تقريباً')(Math.round(n / 30)),
      months: ['يناير', 'فبراير', 'مارس', 'أبريل', 'مايو', 'يونيو', 'يوليو', 'أغسطس', 'سبتمبر', 'أكتوبر', 'نوفمبر', 'ديسمبر'],
      k_next: d => 'الجاية: ' + d, k_late: n => n === 1 ? 'جرعة فات ميعادها' : n + ' جرعات فات ميعادها', k_ok: '✓ مفيش جرعات مستحقة',
      fd_tap: 'دوس عشان تشوف التفاصيل', fd_rate: 'دقيقة واحدة بتساعدنا نخدمكم أحسن', fd_ch: '📈 منحنى النمو',
      fd_ask: 'من غير ما تتصلوا', fd_qa: 'السؤال بيوصل للدكتور', fd_hm: 'القياس بيوصل للعيادة', fd_up: 'صوّروا النتيجة وابعتوها من هنا',
      // ن-٤ «🎁 نقاط الولاء»: the numbers with the Arabic counting rules.
      pt_h: '🎁 نقاط الولاء', pt_w: n => n === 1 ? 'نقطة' : n === 2 ? 'نقطتين' : (n >= 3 && n <= 10) ? 'نقاط' : 'نقطة',
      pt_n: n => n === 0 ? 'مفيش نقاط' : n === 1 ? 'نقطة واحدة' : n === 2 ? 'نقطتين' : (n >= 3 && n <= 10) ? n + ' نقاط' : n + ' نقطة',
      pt_worth: v => 'تساوي خصم لحد ' + v + ' ج.م', pt_fam: 'الرصيد ده للعيلة كلها: كل الإخوات بيجمعوا فيه.',
      pt_soon: (n, d) => '⏳ ' + T.ar.pt_n(n) + ' هتنتهي يوم ' + d, pt_nx: 'المكافأة الجاية', pt_left: n => 'فاضل ' + T.ar.pt_n(n),
      pt_rw: 'المكافآت', pt_can: '✓ تقدروا تاخدوها', pt_maxed: 'اتاخدت', pt_use: 'قولوا للاستقبال وقت الدفع وهما يخصموها لكم.',
      pt_how: 'إزاي جمعنا النقاط دي؟', pt_how_m: (u, p) => 'كل ' + u + ' ج.م بتدفعوها في العيادة = ' + T.ar.pt_n(p),
      pt_how_v: p => 'كل جرعة تطعيم بتاخدوها في العيادة = ' + T.ar.pt_n(p), pt_how_d: d => 'النقطة صالحة ' + d + ' يوم من يوم ما اتكسبت.',
      pt_from_m: n => 'من الفلوس: ' + T.ar.pt_n(n), pt_from_v: (n, d) => 'من التطعيمات (' + T.ar.gv_n(d) + '): ' + T.ar.pt_n(n), pt_used: n => 'اتاخد منها: ' + T.ar.pt_n(n),
      pt_sub: (b, v) => T.ar.pt_n(b) + (v > 0 ? ' · خصم لحد ' + v + ' ج.م' : ''),
      guide: 'المواعيد استرشادية حسب سجل العيادة، والدكتور بيأكدها في الزيارة.',
      sp_range: (a, b) => 'أي يوم من ' + a + ' لحد ' + b, sp_tests: 'الفحوص المطلوبة: ', sp_wait: 'العيادة هتبلّغكم بالميعاد', k_spec: (d) => 'المراجعة: ' + d,
      months: ['يناير', 'فبراير', 'مارس', 'أبريل', 'مايو', 'يونيو', 'يوليو', 'أغسطس', 'سبتمبر', 'أكتوبر', 'نوفمبر', 'ديسمبر']
    },
    en: {
      other: 'عربي', back_site: 'Back to the website', site_s: 'Website', ad_tag: 'Notice', offer_tag: 'Offer', close: 'Close',
      snow_off: 'Turn snow off', snow_on: 'Turn snow on', occ_from: 'From all of us at ', ph: 'Phone',
      occ_ramadan: 'Ramadan Kareem, little heroes! Wishing you a blessed month', occ_eidFitr: 'Happy Eid! Wishing every child a sweet and joyful Eid',
      occ_eidAdha: 'Eid al-Adha Mubarak! Health and happiness to every child', occ_newyear: 'Happy New Year! Wishing your children a year full of health and play',
      t_p: "🔒 Your child's record", t_f: "🔒 Your children's record", t_c: '🔒 Vaccination certificate', t_rx: '🔒 Prescription', t_r: '🔒 Medical report',
      lead: "Enter your child's date of birth and the last 4 digits of a family mobile number registered at the clinic.",
      lead_f: "Enter the date of birth of any of your children and the last 4 digits of a family mobile number registered at the clinic.",
      lead_dob: "Enter your child's date of birth.", lead_code: 'Enter the 6-digit code from the clinic\'s message.',
      dob: 'Date of birth', dd: 'Day', mm: 'Month', yy: 'Year', p4: 'Last 4 digits of the mobile', code: 'Code',
      reg: 'Registered numbers:', r_father: 'Father', r_mother: 'Mother', r_guardian: 'Guardian', r_self: "Child's own", r_other: 'Registered number',
      go: 'Open', opening: 'Opening… this may take a couple of seconds', remember: 'Remember me on this phone', forget: 'Forget this phone',
      forget_bio: 'Forget this phone (and the fingerprint)', bio_open: '🔐 Open with fingerprint', bio_fail: 'The fingerprint did not open it. Type the details as usual.',
      bio_ask: 'Open this page next time with your fingerprint or face?', bio_on: '🔐 Turn on fingerprint', bio_later: 'Not now',
      bio_cant: 'This phone cannot open the page with a fingerprint. You can tick «Remember me» instead.',
      app_save: '📲 Save to phone', app_ios1: 'Tap the Share button (the square with an arrow ⬆) in Safari.', app_ios2: 'Choose «Add to Home Screen».', app_ios3: 'Tap «Add»: the icon appears with your apps.',
      app_inapp: 'Open the page in Chrome first (⋮ → Open in browser), then save it.', app_inapp_ios: 'Open the page in Safari first (⋯ → Open in Safari), then save it.',
      credit1: 'PediaPro · Developed by Eng. Mohamed Khafaga',
      credit2: '© 2026 Eng. Mohamed Khafaga · All rights reserved · Protected under Egyptian Law No. 82 of 2002.',
      safe: 'This page is encrypted and opens only with these details, for a limited time. We count openings and the approximate country, with no personal data.',
      pick: 'Choose the day, month and year.', need4: 'Enter the last 4 digits.', need6: 'The code is 6 digits.',
      sv_title: 'Save your child’s page on your phone', sv_hide: 'Hide', sv_show: 'Show',
      sv_why: 'Open it with one tap from your home screen, without looking for the prescription or the certificate.',
      sv_and1: 'Tap the menu (⋮) at the top of Chrome.', sv_and2: 'Choose “Install app” or “Add to Home screen”.', sv_and3: 'Tap “Install”: the clinic’s icon appears with your apps.',
      sv_pc1: 'Open the page in Chrome or Edge.', sv_pc2: 'Click the install button in the address bar, or the menu (⋮) then “Install”.', sv_pc3: 'The clinic’s icon appears on your desktop.',
      ad_more: 'Details', ad_msg: 'Hello, I would like to advertise on the parents’ page of {c}.',
      wa_code: 'The code you received on WhatsApp', wa_go: 'Confirm the code',
      wa_sent: 'To protect your child’s data, we sent a 6-digit code on WhatsApp to the registered guardian’s number. The code is asked for once on each new device.',
      wa_desk: 'To protect your child’s data, the clinic will send a 6-digit code on WhatsApp to the registered guardian’s number during working hours. The code is asked for once on each new device.',
      wa_bad: n => 'The code is not correct. ' + n + ' tries left.', wa_exp: 'The code has expired. Press “Open” again to get a new one.',
      wa_many: 'Too many codes were asked for in an hour. Please try again a little later.',
      bad: "The details don't match.", left: n => n + ' attempts left.', many: n => 'Too many attempts. Try again in ' + n + ' minutes.', day: 'Too many attempts today. Try tomorrow or call the clinic.',
      gone: 'This page is not available now — it expired or was closed. Please call the clinic.', badlink: 'This link is incomplete. Open it again from the message or scan the code.',
      fail: "It didn't open. Try again.", tamper: 'Something is wrong with this page. Please call the clinic.',
      updated: d => 'Last updated ' + d, until: d => 'Available until ' + d, print: '⬇️ Save PDF / Print',
      home: 'Open the link the clinic sent you, or scan the QR code printed on the paper.',
      ask_h: '📝 Ask the clinic', ask_sent: 'Sent ✅ — the clinic will let you know when it is ready.', ask_dup: 'This was already asked for and is waiting.',
      hm_h: '📏 Add a measurement taken at home', hm_note: "It goes to the clinic. Until someone there confirms it, it shows on the chart here in orange as a measurement for now, and it is not in the child's file.",
      hm_day: 'Day measured', hm_send: 'Send', hm_sent: 'Sent ✅ — it will show on the chart for now once it reaches the clinic, until they confirm it.', hm_empty: 'Fill in at least one number.',
      hm_bad: 'That number does not look right. Please check it.', hm_many: 'Many measurements were sent. Call the clinic or try tomorrow.',
      hm_wait: 'Waiting for the clinic', hm_ok: 'Confirmed by the clinic ✅', hm_no: 'Not confirmed by the clinic',
      hm_note_heart: 'The reading reaches the clinic, and someone there confirms it before it goes into the child\'s file.', hm_sent_sugar: 'Sent ✅ — waiting for the clinic to confirm; the doctor sees it at the visit.', hm_sent_sz: 'Recorded ✅ — waiting for the clinic to confirm; the doctor sees it at the visit.', hm_note_sz: 'Record the day of the seizure, how many there were that day, how many minutes the longest lasted if you timed it (under a minute? type 0.5), and whether you gave the rescue medicine. It reaches the clinic, someone there confirms it, and the doctor sees it at the visit. This is not for emergencies: if a seizure is happening now, do what the doctor told you.', hm_note_sugar: 'Type the meter\'s reading as it showed, in the box for the time it was taken, and leave the rest empty. It reaches the clinic, someone there confirms it, and the doctor sees it at the visit. This is not for emergencies: if the sugar is low or high with symptoms, do what the doctor told you and call the clinic.', hm_sx_warn: 'Sent ✅. If these signs are happening now, see «Call the doctor straight away» above.',
      ask_many: 'Too many requests are waiting. Please call the clinic.', ask_fail: "It wasn't sent. Try again.", ask_again: 'Open the page again and retry.',
      st_new: 'Waiting', st_done: 'Ready ✅', st_pick: 'Collect it from the clinic',
      pay_btn: '💳 Pay online', pay_h: 'Pay by InstaPay or wallet', pay_amount: 'Amount: {n} EGP',
      pay_insta: 'InstaPay', pay_wallet: 'Wallet', pay_to: 'Name: {n}', pay_code: 'Write this code in the transfer note:',
      pay_copy: 'Copy', pay_code_l: 'Code', pay_copied: 'Copied ✓', pay_how: 'Paid by', pay_ref: 'Transaction number',
      pay_ref_ph: 'The number in the transfer message', pay_send: 'I paid, send the number',
      pay_sent: 'Sent ✅ — the clinic will check the money arrived and it will show here.',
      pay_note: 'The clinic confirms the payment itself once it sees the money.',
      pay_wait: 'Payment waiting to be confirmed', pay_ok: 'Paid ✅', pay_no: 'We did not receive the transfer — pay again or call us',
      pay_bad_ref: 'Write the transaction number as in the message (English letters and digits).', pay_fail: 'Not sent. Try again in a while.',
      ask_sent_appt: 'Sent ✅ — the reception will call you to confirm the time.', st_booked: 'Booked ✅', st_call: 'Please call the clinic',
      vx_h: '💡 Vaccines suited to {n}\'s age', vx_note: 'A suggestion from the clinic by age. The decision comes after you talk to the doctor.', vx_ask: '💬 Ask the clinic about this vaccine', vx_brands: 'Available at the clinic:', vx_sent: 'Sent ✅ — someone from the clinic will call you.', vx_waiting: 'Sent — we will call you', st_answered: 'Answered ✅',
      ch_note: ref => 'Each line is the share of children of the same age at or below it: 3%, 15%, 50% (the middle), 85% and 97%, by the ' + ref + ' reference. The dots are your child\'s measurements at the clinic. Ask the doctor about anything on the chart.',
      ch_corr: 'The age on the chart is corrected, because the child was born early.', ch_birth: 'The hollow dot is the birth weight.', ch_home: 'A square is a measurement taken at home and confirmed by the clinic.',
      ch_tmp: 'The orange diamond is your measurement from home: for now, until the clinic confirms it.',
      up_h: '📎 Asked for your child', up_note: 'Tests and scans the doctor asked for, done elsewhere. Take a photo of the result or report (or upload a PDF) and send it here; it reaches the doctor on the order itself.',
      up_btn: 'Upload the result', up_open: 'Not yet', up_sent: 'With the doctor ⏳', up_seen: 'The doctor has seen it ✅',
      up_going: 'Uploading {n} of {of}…', up_done: 'Uploaded ✅ — the doctor will see it.', up_bad: 'This file is not a photo or a PDF, or it is larger than 3 MB.', up_many: 'Too many uploads today. Try tomorrow or send it to the clinic.', ch_tmp_t: 'for now — waiting for the clinic',
      ch_m: 'Age in months', ch_y: 'Age in years', ch_reads: 'Readings', ch_date: 'Date', ch_val: 'Measurement',
      qa_h: '💬 Ask the doctor', qa_warn: 'This is not for emergencies. If your child is unwell now, call the clinic or go to the emergency room.',
      qa_ph: 'Write your question for the doctor…', qa_send: 'Send the question', qa_empty: 'Write the question first.', qa_sent: 'Sent ✅ — the doctor will reply here on this page.',
      qa_dup: 'Your question already arrived — the doctor will reply here.', qa_many: 'Several questions are waiting — wait for the doctor’s reply first.',
      qa_you: 'Your question:', qa_wait: 'Waiting for the doctor ⏳', qa_doc: 'The doctor', qa_see: 'The doctor needs to see your child — call the clinic to book.',
      qa_see_book: 'The doctor needs to see your child — ask for an appointment from «Ask the clinic» below.',
      rate_h: '⭐ Rate the visit', rate_btn: 'Rate the visit of', rate_note: 'Your opinion reaches the clinic; this page does not send your name.',
      hours: '🗓️ Clinic hours', call: 'Call', wa: "Clinic's WhatsApp", map: 'Open map', loc: 'en-GB',
      nx_h: 'Next dose', nx_dose: (d, of) => 'Dose ' + d + ' of ' + of,
      ok_h: 'No doses due right now', ok_s: 'We will remind you when a dose is coming up.',
      late_h: '⏰ Missed doses — call us to book', late_was: d => 'was ' + d,
      later_h: '📅 Later doses', gv_h: '✅ Vaccines given',
      gv_doses: 'Doses', gv_vax: 'Vaccines', gv_years: 'Years', gv_last: d => 'Last ' + d,
      gv_n: n => n === 1 ? '1 dose' : n + ' doses',
      rel: n => n === 0 ? 'Today' : n === 1 ? 'Tomorrow' : n < 60 ? 'In ' + n + ' days' : 'In about ' + Math.round(n / 30) + ' months',
      months: ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'],
      k_next: d => 'Next: ' + d, k_late: n => n === 1 ? '1 missed dose' : n + ' missed doses', k_ok: '✓ Nothing due',
      fd_tap: 'Tap to see details', fd_rate: 'One minute helps us serve you better', fd_ch: '📈 Growth chart',
      fd_ask: 'Without a phone call', fd_qa: 'The question goes to the doctor', fd_hm: 'The reading goes to the clinic', fd_up: 'Photograph the result and send it here',
      pt_h: '🎁 Loyalty points', pt_w: n => n === 1 ? 'point' : 'points', pt_n: n => n === 0 ? 'No points' : n === 1 ? '1 point' : n + ' points',
      pt_worth: v => 'Worth up to EGP ' + v + ' off', pt_fam: 'This balance belongs to the whole family: brothers and sisters all add to it.',
      pt_soon: (n, d) => '⏳ ' + T.en.pt_n(n) + ' expire on ' + d, pt_nx: 'Next reward', pt_left: n => T.en.pt_n(n) + ' to go',
      pt_rw: 'Rewards', pt_can: '✓ Yours to take', pt_maxed: 'Taken', pt_use: 'Tell the front desk when you pay and they will take it off.',
      pt_how: 'How did we earn these points?', pt_how_m: (u, p) => 'Every EGP ' + u + ' you pay at the clinic = ' + T.en.pt_n(p),
      pt_how_v: p => 'Every vaccine dose given at the clinic = ' + T.en.pt_n(p), pt_how_d: d => 'A point lasts ' + d + ' days from the day it was earned.',
      pt_from_m: n => 'From payments: ' + T.en.pt_n(n), pt_from_v: (n, d) => 'From vaccines (' + T.en.gv_n(d) + '): ' + T.en.pt_n(n), pt_used: n => 'Used: ' + T.en.pt_n(n),
      pt_sub: (b, v) => T.en.pt_n(b) + (v > 0 ? ' · up to EGP ' + v + ' off' : ''),
      guide: "Dates are a guide from the clinic's records; the doctor confirms them at the visit.",
      sp_range: (a, b) => 'Any day from ' + a + ' to ' + b, sp_tests: 'Tests: ', sp_wait: 'The clinic will tell you the day', k_spec: (d) => 'Review: ' + d,
      months: ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']
    }
  }
  let L = 'ar'
  // اللغة من لغة الجهاز بس، من غير زرار (صاحب العيادة، ٢٩ ديسمبر)
  try { L = (navigator.language || '').toLowerCase().startsWith('ar') ? 'ar' : 'en'; localStorage.removeItem('pp_lang') } catch (e) {}
  if (!T[L]) L = 'ar'
  // Labels as words only, no emoji (صاحب العيادة، ٢٩ ديسمبر: «بلاش الايكونات …
  // خلى الشكل احترافي وايليجانت»).
  const plain = v => typeof v === 'string' ? v.replace(/(?![©®™])[\p{Extended_Pictographic}\uFE0F\u200D]/gu, '').replace(/\s{2,}/g, ' ').replace(/\s+([—،,.])/g, '$1').trim() : v
  const t = k => plain(T[L][k])
  const el = (tag, cls, txt) => { const e = document.createElement(tag); if (cls) e.className = cls; if (txt != null) e.textContent = txt; return e }
  const digits = s => String(s || '').replace(/[٠-٩]/g, d => '٠١٢٣٤٥٦٧٨٩'.indexOf(d)).replace(/[۰-۹]/g, d => '۰۱۲۳۴۵۶۷۸۹'.indexOf(d)).replace(/[^0-9]/g, '')
  const pick = (o, k) => (L === 'en' && o[k + '_en']) ? o[k + '_en'] : (o[k] || o[k + '_ar'] || '')

  const parts = location.pathname.split('/').filter(Boolean)
  const KIND = parts[0] || '', ID = parts[1] || ''
  // ── احفظ على الموبايل والبصمة (أ-١٥) ──
  // من الأيقونة الصفحة بتتفتح من غير الجزء اللي بعد # (المانيفست مابيعرفش
  // المفتاح)، فبتلاقيه في الموبايل نفسه: اتحفظ أول مرة اتفتحت.
  const KK = 'pp_k_' + KIND + ID, BK = 'pp_b_' + KIND + ID, BN = 'pp_bn_' + KIND + ID
  let KEY = (location.hash || '').slice(1)
  const APP = (window.matchMedia && matchMedia('(display-mode: standalone)').matches) || navigator.standalone === true
  const UA = navigator.userAgent || ''
  const IOS = /iPad|iPhone|iPod/.test(UA) || (/Macintosh/.test(UA) && navigator.maxTouchPoints > 1)
  const INAPP = /FBAN|FBAV|Instagram|WhatsApp|Messenger/i.test(UA)
  const SRC = APP ? 'app' : (new URLSearchParams(location.search).get('s') || '')
  const SK = 'pp_s_' + KIND + ID
  // علامة الموبايل بعد كود واتساب (لو العيادة مشغّلة الكود): بتتبعت مع كل طلب للصفحة دي.
  const DK = 'pp_dv_' + KIND + ID
  let DEVT = '', waMode = null
  {
    const nf = window.fetch.bind(window), pre = '/api/' + KIND + '/' + ID + '/'
    window.fetch = (u, o) => {
      if (DEVT && typeof u === 'string' && u.startsWith(pre) && o && typeof o.body === 'string') {
        try { const x = JSON.parse(o.body); if (x && typeof x === 'object') { x.dev = DEVT; o = Object.assign({}, o, { body: JSON.stringify(x) }) } } catch (e) {}
      }
      return nf(u, o)
    }
  }
  const APPABLE = KIND === 'p' || KIND === 'f'
  let promptEv = null, bioPending = '', appCounted = false
  // The count says only which phone kind: its model when the browser tells it
  // (Android), never anything about the family.
  const stat = async e => {
    let m = ''
    try { if (navigator.userAgentData && navigator.userAgentData.getHighEntropyValues) m = String((await navigator.userAgentData.getHighEntropyValues(['model'])).model || '') } catch (x) {}
    fetch('/api/appstat', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ e, k: KIND, i: ID, m: m.slice(0, 32) }) }).catch(() => {})
  }
  const has = k => { try { return !!localStorage.getItem(k) } catch (e) { return false } }
  const u8 = n => crypto.getRandomValues(new Uint8Array(n))
  const b64e = buf => btoa(String.fromCharCode.apply(null, Array.from(new Uint8Array(buf))))
  const b64d = x => Uint8Array.from(atob(x), c => c.charCodeAt(0))
  const enc = x => new TextEncoder().encode(x)
  // اللي بيتحفظ على الموبايل (مفتاح اللينك و«افتكرني») بيتشفّر بمفتاح AES اتعمل على
  // الموبايل ده ومايتطلعش منه (non-extractable، في IndexedDB): نسخة من التخزين
  // (باك أب، أو برنامج تاني بيقرا) مالهاش لازمة بره الموبايل ده.
  function idb(mode, fn) {
    return new Promise((ok, no) => {
      const r = indexedDB.open('pp_dev', 1)
      r.onupgradeneeded = () => r.result.createObjectStore('k')
      r.onerror = () => no(r.error)
      r.onsuccess = () => {
        const db = r.result, tx = db.transaction('k', mode), q = fn(tx.objectStore('k'))
        tx.oncomplete = () => { db.close(); ok(q && q.result) }
        tx.onerror = tx.onabort = () => { db.close(); no(tx.error) }
      }
    })
  }
  async function devKey(make) {
    let k = await idb('readonly', st => st.get('dev'))
    if (!k && make) {
      k = await crypto.subtle.generateKey({ name: 'AES-GCM', length: 256 }, false, ['encrypt', 'decrypt'])
      await idb('readwrite', st => st.put(k, 'dev'))
    }
    return k || null
  }
  async function keep(name, value) {
    try {
      const k = await devKey(true), iv = u8(12)
      const ct = await crypto.subtle.encrypt({ name: 'AES-GCM', iv }, k, enc(value))
      localStorage.setItem(name, 'v1.' + b64e(iv) + '.' + b64e(ct))
    } catch (e) { try { localStorage.removeItem(name) } catch (x) {} }
  }
  async function load(name) {
    try {
      const v = (localStorage.getItem(name) || '').split('.')
      if (v.length !== 3 || v[0] !== 'v1') { localStorage.removeItem(name); return '' }
      const k = await devKey(false)
      if (!k) { localStorage.removeItem(name); return '' }
      const pt = await crypto.subtle.decrypt({ name: 'AES-GCM', iv: b64d(v[1]) }, k, b64d(v[2]))
      return new TextDecoder().decode(pt)
    } catch (e) { try { localStorage.removeItem(name) } catch (x) {} return '' }
  }
  function appHead() {
    if (!APPABLE) return
    if (IOS) {
      // آيفون: من غير مانيفست، علشان «إضافة للشاشة الرئيسية» تحفظ اللينك كله.
      [['apple-mobile-web-app-capable', 'yes'], ['apple-mobile-web-app-title', pick(brand, 'short') || pick(brand, 'name') || 'PediaPro']].forEach(([n, c]) => {
        let m = document.querySelector('meta[name="' + n + '"]'); if (!m) { m = document.createElement('meta'); m.name = n; document.head.appendChild(m) }
        m.content = c
      })
      return
    }
    if (!document.querySelector('link[rel=manifest]')) {
      const l = document.createElement('link'); l.rel = 'manifest'; l.href = '/' + KIND + '/' + ID + '/app.webmanifest' + (L === 'en' ? '?l=en' : '')
      document.head.appendChild(l)
    }
    if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(() => {})
  }
  addEventListener('beforeinstallprompt', e => { e.preventDefault(); promptEv = e; if (payload) render() })
  addEventListener('appinstalled', () => { promptEv = null; stat('install'); if (payload) render() })
  async function bioPossible() {
    if (!window.PublicKeyCredential || !navigator.credentials || !window.crypto || !crypto.subtle) return false
    try { if (!await PublicKeyCredential.isUserVerifyingPlatformAuthenticatorAvailable()) return false } catch (e) { return false }
    try { if (PublicKeyCredential.getClientCapabilities) { const c = await PublicKeyCredential.getClientCapabilities(); if (c && c['extension:prf'] === false) return false } } catch (e) {}
    return true
  }
  async function bioKey(out) {
    const base = await crypto.subtle.importKey('raw', out, 'HKDF', false, ['deriveKey'])
    return crypto.subtle.deriveKey({ name: 'HKDF', hash: 'SHA-256', salt: enc('pp-bio'), info: enc(KIND + ID) }, base, { name: 'AES-GCM', length: 256 }, false, ['encrypt', 'decrypt'])
  }
  async function prfGet(credId, salt) {
    const a = await navigator.credentials.get({ publicKey: { challenge: u8(32), rpId: location.hostname, allowCredentials: [{ type: 'public-key', id: credId }],
      userVerification: 'required', timeout: 60000, extensions: { prf: { eval: { first: salt } } } } })
    const r = a && a.getClientExtensionResults().prf
    return r && r.results && r.results.first
  }
  // مفتاح جوّه الموبايل (Passkey) بيطلّع سر (PRF) ماحدش يوصله غير بالبصمة أو
  // الوش؛ وبيانات الفتح بتتشفّر بيه وتتحفظ هنا. مفيش حاجة بتروح للسيرفر.
  async function enableBio(secret) {
    const salt = u8(32), name = pick(brand, 'name') || 'PediaPro'
    const c = await navigator.credentials.create({ publicKey: { challenge: u8(32), rp: { name, id: location.hostname },
      user: { id: u8(16), name: KIND + ID, displayName: name },
      pubKeyCredParams: [{ type: 'public-key', alg: -7 }, { type: 'public-key', alg: -257 }],
      authenticatorSelection: { authenticatorAttachment: 'platform', residentKey: 'discouraged', userVerification: 'required' },
      timeout: 60000, extensions: { prf: { eval: { first: salt } } } } })
    const ext = (c && c.getClientExtensionResults().prf) || {}
    if (ext.enabled === false) return false
    let out = ext.results && ext.results.first
    if (!out) out = await prfGet(c.rawId, salt)
    if (!out) return false
    const iv = u8(12)
    const ct = await crypto.subtle.encrypt({ name: 'AES-GCM', iv, additionalData: enc('pp-bio:' + KIND + ID) }, await bioKey(out), enc(secret))
    localStorage.setItem(BK, JSON.stringify({ c: b64e(c.rawId), s: b64e(salt), iv: b64e(iv), ct: b64e(ct) }))
    localStorage.removeItem(SK)
    stat('bio')
    return true
  }
  async function openBio() {
    let b = null; try { b = JSON.parse(localStorage.getItem(BK) || 'null') } catch (e) {}
    if (!b) return
    $('bio').disabled = true; say('opening')
    try {
      const out = await prfGet(b64d(b.c), b64d(b.s))
      if (!out) throw new Error('no prf')
      const pt = await crypto.subtle.decrypt({ name: 'AES-GCM', iv: b64d(b.iv), additionalData: enc('pp-bio:' + KIND + ID) }, await bioKey(out), b64d(b.ct))
      await doOpen(new TextDecoder().decode(pt), true, true)
    } catch (e) { say('bio_fail', true) } finally { $('bio').disabled = false }
  }
  // مفتاح الموبايل نفسه (pp_dev) بيفضل: ممكن يكون فيه صفحة تانية محفوظة على نفس الموبايل.
  function forgetAll() { [SK, BK, KK, BN].forEach(k => { try { localStorage.removeItem(k) } catch (e) {} }) }
  function saveCard() {
    if (!APPABLE || APP) return null
    // «احفظ صفحة طفلكم على الموبايل»: كارت ظاهر للي جاي من الروشتة أو الشهادة، يتطوي بلمسة،
    // والموبايل بيفتكر إنه اتطوى. مابيظهرش خالص لو الصفحة مفتوحة من الأيقونة (APP).
    const FK = 'pp_savefold_' + KIND + ID
    const d = el('details', 'savecard'); let folded = false
    try { folded = localStorage.getItem(FK) === '1' } catch (e) {}
    d.open = !folded
    const sm = el('summary'); sm.appendChild(el('b', '', t('sv_title'))); sm.appendChild(el('span', 'svfold', t(folded ? 'sv_show' : 'sv_hide')))
    d.appendChild(sm)
    d.addEventListener('toggle', () => { try { localStorage.setItem(FK, d.open ? '0' : '1') } catch (e) {}; sm.lastChild.textContent = t(d.open ? 'sv_hide' : 'sv_show') })
    const body = el('div', 'apphelp')
    body.appendChild(el('p', 'svwhy', t('sv_why')))
    if (promptEv) {
      const b = el('button', 'btn small', t('app_save'))
      b.onclick = async () => { const ev = promptEv; promptEv = null; ev.prompt(); try { await ev.userChoice } catch (e) {}; if (payload) render(); else d.remove() }
      body.appendChild(b)
    } else if (INAPP) body.appendChild(el('p', '', t(IOS ? 'app_inapp_ios' : 'app_inapp')))
    else {
      const ks = IOS ? ['app_ios1', 'app_ios2', 'app_ios3'] : /Android/.test(UA) ? ['sv_and1', 'sv_and2', 'sv_and3'] : ['sv_pc1', 'sv_pc2', 'sv_pc3']
      const ol = el('ol'); ks.forEach(k => ol.appendChild(el('li', '', t(k)))); body.appendChild(ol)
    }
    d.appendChild(body)
    return d
  }
  // «📲 احفظ على الموبايل» و«🔐 افتح بالبصمة» تحت اسم الطفل.
  function appBar() {
    if (!APPABLE) return null
    const box = el('div', 'appbar'); let any = false
    if (bioPending) {
      any = true
      const row = el('div', 'bioask')
      row.appendChild(el('span', '', t('bio_ask')))
      const yes = el('button', 'btn small', t('bio_on')), no = el('button', 'lnk', t('bio_later'))
      const msg = el('p', 'note bmsg')
      yes.onclick = async () => {
        yes.disabled = true
        let ok = false
        try { ok = await enableBio(bioPending) } catch (e) { ok = false }
        bioPending = ''
        if (ok) { render(); return }
        msg.textContent = t('bio_cant'); yes.remove(); no.remove()
      }
      no.onclick = () => { bioPending = ''; try { localStorage.setItem(BN, String(Date.now())) } catch (e) {}; render() }
      const act = el('span', 'bioact'); act.appendChild(yes); act.appendChild(no)
      row.appendChild(act); box.appendChild(row); box.appendChild(msg)
    }
    const sc = saveCard(); if (sc) { any = true; box.appendChild(sc) }
    return any ? box : null
  }
  let brand = {}, meta = null, payload = null, opened = null, lastMsg = null, CHECK = ''
  const asked = {}

  function applyLang() {
    document.documentElement.lang = L; document.documentElement.dir = L === 'ar' ? 'rtl' : 'ltr'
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
    const addr = pick(b, 'address'); $('addr').textContent = addr ? addr + ' ' : ''
    if (addr && /^https:\/\//.test(b.map || '')) { const a = el('a', '', t('map')); a.href = b.map; a.target = '_blank'; a.rel = 'noopener'; $('addr').appendChild(a) }
    const ann = pick(b, 'announce'); $('ann').textContent = ''; $('ann').hidden = true
    $('ad').hidden = !(list.length || acts.childNodes.length || addr)
    document.title = (t('t_' + KIND) || '').replace('🔒 ', '') + (pick(b, 'name') ? ' | ' + pick(b, 'name') : '')
    renderSite(b, list, addr)
  }
  // ── شكل الموقع (pp-20): رأس الصفحة زي الموقع، الإعلان، المناسبات، آخر الصفحة ──
  // صاحب العيادة (٢٩ ديسمبر): «نفس النمط ونفس العين» — the family should not feel
  // they left the clinic's website. Everything here is text or a checked https link.
  const httpsOk = v => typeof v === 'string' && /^https:\/\/[^\s"'<>]+$/.test(v)
  const isoDay = d => d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0')
  const reduceMo = !!(window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches)
  const src0 = v => !!v
  // الإعلانات: كروت بتتقلب لوحدها، بشعارات المعلن وبحركة خفيفة، و«أعلن معنا» على واتساب العيادة.
  // كل إعلان بيتعد مرة في اليوم لما يظهر ولما حد يضغط عليه (من غير أي حاجة عن الأسرة).
  const adSeen = {}
  const adStat = (a, e) => { const k = a + ':' + e; if (adSeen[k]) return; adSeen[k] = 1
    fetch('/api/adstat', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ a, e, k: KIND, i: ID }) }).catch(() => {}) }
  function renderAds(b, ann) {
    const box = $('adbox'); box.textContent = ''
    if (renderAds.timer) { clearInterval(renderAds.timer); renderAds.timer = 0 }
    let ads = Array.isArray(b.ads) ? b.ads : []
    if (!ads.length && ann) ads = [{ id: '', text_ar: ann, text_en: ann }]
    const rent = b.ads_rent && b.whatsapp ? b.ads_rent : null
    box.hidden = !ads.length && !rent
    if (box.hidden) return
    const pickL = (a, k) => String((L === 'en' ? a[k + '_en'] : a[k + '_ar']) || a[k + '_ar'] || a[k + '_en'] || '')
    const wrap = el('div', 'adr'), cards = []
    ads.forEach((a, i) => {
      const c = el('div', 'ocard adc' + (i ? '' : ' on'))
      const top = el('div', 'adt')
      top.appendChild(el('span', 'offer-tag', pickL(a, 'tag') || t('ad_tag')))
      if (a.logos && a.logos.length) {
        const lg = el('span', 'adl')
        a.logos.forEach((u, j) => { const im = el('img'); im.src = u; im.alt = ''; im.style.animationDelay = (0.15 + j * 0.12) + 's'; lg.appendChild(im) })
        top.appendChild(lg)
      }
      c.appendChild(top)
      c.appendChild(el('p', '', pickL(a, 'text')))
      const href = a.href || (a.phone ? 'https://wa.me/' + (a.phone.startsWith('0') ? '2' + a.phone : a.phone) : '')
      if (href) {
        const go = el('a', 'ocard-btn', pickL(a, 'btn') || t('ad_more')); go.href = href; go.target = '_blank'; go.rel = 'noopener'
        go.onclick = () => a.id && adStat(a.id, 'click'); c.appendChild(go)
      }
      c.dataset.id = a.id || ''
      wrap.appendChild(c); cards.push(c)
    })
    if (cards.length) box.appendChild(wrap)
    let at = 0
    const show = i => { cards.forEach((c, j) => c.classList.toggle('on', j === i)); at = i
      if (dots) [...dots.children].forEach((d, j) => d.setAttribute('aria-current', String(j === i)))
      if (cards[i] && cards[i].dataset.id) adStat(cards[i].dataset.id, 'view') }
    let dots = null
    if (cards.length > 1) {
      dots = el('div', 'add')
      cards.forEach((c, i) => { const d = el('button'); d.type = 'button'; d.setAttribute('aria-label', String(i + 1)); d.onclick = () => show(i); dots.appendChild(d) })
      box.appendChild(dots)
      let hold = false; wrap.onmouseenter = () => { hold = true }; wrap.onmouseleave = () => { hold = false }
      renderAds.timer = setInterval(() => { if (!hold && !document.hidden) show((at + 1) % cards.length) }, (b.ads_secs || 6) * 1000)
    }
    if (cards.length) show(0)
    if (rent) {
      const wa = String(b.whatsapp).replace(/[^0-9]/g, '')
      const r = el('a', 'adrent', String((L === 'en' ? rent.en : rent.ar) || rent.ar || ''))
      r.href = 'https://wa.me/' + (wa.startsWith('0') ? '2' + wa : wa) + '?text=' + encodeURIComponent(t('ad_msg').replace('{c}', pick(b, 'name') || ''))
      r.target = '_blank'; r.rel = 'noopener'; r.onclick = () => adStat('contact', 'contact')
      box.appendChild(r)
    }
  }
  function renderSite(b, hours, addr) {
    const site = httpsOk(b.site) ? b.site : ''
    // The doctor, as on the website: under the clinic's name and in the footer.
    const doc = b.doctor && typeof b.doctor === 'object' ? b.doctor : {}
    const dn = String((L === 'en' ? doc.en : doc.ar) || doc.ar || doc.en || ''), dt = String((L === 'en' ? doc.title_en : doc.title_ar) || doc.title_ar || '')
    $('docn').textContent = dn; $('docn').hidden = !dn
    $('docm').textContent = dn; $('docm').hidden = !dn
    $('fdoc').textContent = dn + (dn && dt ? ' · ' : '') + dt
    // The logo turns with the night look, as the website's does (its light version).
    const lightLogo = /^data:image\/(png|jpeg|webp|gif);base64,/.test(b.logo || '') ? b.logo : ''
    const darkLogo = (/^data:image\/(png|jpeg|webp|gif);base64,/.test(b.logo_dark || '') || httpsOk(b.logo_dark)) ? b.logo_dark : ''
    const turnLogo = () => {
      const night = !!(window.matchMedia && matchMedia('(prefers-color-scheme: dark)').matches) && !!darkLogo
      const src = night ? darkLogo : lightLogo
      if (src && $('logo').getAttribute('src') !== src) $('logo').src = src
      $('logo').classList.toggle('dk', night)
    }
    turnLogo()
    $('brandb').classList.toggle('haslogo', !!lightLogo)
    if (src0(lightLogo) && !reduceMo && !renderSite.grown) {
      renderSite.grown = true
      let seen = false; try { seen = sessionStorage.getItem('pp_logo_in') === '1'; sessionStorage.setItem('pp_logo_in', '1') } catch (e) {}
      if (!seen) $('brandb').classList.add('grow')
    }
    if (window.matchMedia && !renderSite.watch) { renderSite.watch = true; const mq = matchMedia('(prefers-color-scheme: dark)'); (mq.addEventListener ? mq.addEventListener('change', () => renderSite.turn && renderSite.turn()) : mq.addListener(() => renderSite.turn && renderSite.turn())) }
    renderSite.turn = turnLogo
    const bb = $('brandb'); if (site) bb.href = site; else bb.removeAttribute('href')
    const nav = $('links'); nav.textContent = ''
    ;(Array.isArray(b.links) ? b.links : []).filter(x => x && httpsOk(x.href)).slice(0, 8).forEach(x => {
      const a = el('a', '', String((L === 'en' ? x.en : x.ar) || x.ar || x.en || '')); a.href = x.href; nav.appendChild(a)
    })
    nav.hidden = !nav.childNodes.length
    // On a phone the links wait at the bottom of the page, so the form comes first.
    const fl = $('flinks'); fl.textContent = ''
    nav.querySelectorAll('a').forEach(a => fl.appendChild(a.cloneNode(true)))
    fl.hidden = !fl.childNodes.length
    // The clinic's notice («الإعلان» in the program) as the website's offer strip.
    const ann = pick(b, 'announce'), of = $('offer'); of.textContent = ''
    let closed = false; try { closed = sessionStorage.getItem('pp_offer_x') === ann } catch (e) {}
    of.hidden = !ann || closed
    if (ann && !closed) {
      const w = el('div', 'offer-in')
      w.appendChild(el('span', 'offer-tag', t('ad_tag'))); w.appendChild(el('span', 'offer-txt', ann))
      const x = el('button', 'offer-x', '×'); x.type = 'button'; x.setAttribute('aria-label', t('close'))
      x.onclick = () => { try { sessionStorage.setItem('pp_offer_x', ann) } catch (e) {}; of.hidden = true }
      w.appendChild(x); of.appendChild(w)
      if (!reduceMo && !of.dataset.shown) { of.classList.add('anim'); of.dataset.shown = '1' }
    }
    // The same notice again in the page, as the website's offer card: the
    // strip can be closed, this stays (صاحب العيادة: «مساحة الاعلان فين»).
    renderAds(b, ann)
    // The footer, as on the website.
    $('fname').textContent = pick(b, 'name') || ''
    $('faddr').textContent = addr || ''
    const fp = $('fph'); fp.textContent = ''
    ;(Array.isArray(b.phones) ? b.phones : []).slice(0, 4).forEach(ph => {
      const n = digits(ph); if (n.length < 6) return
      const p = el('p', '', t('ph') + ': '); const a = el('a', '', n); a.href = 'tel:' + n; a.dir = 'ltr'; p.appendChild(a); fp.appendChild(p)
    })
    const wa = digits(b.whatsapp)
    if (wa.length >= 8) { const p = el('p'); const a = el('a', '', t('wa')); a.href = 'https://wa.me/' + wa; a.target = '_blank'; a.rel = 'noopener'; p.appendChild(a); fp.appendChild(p) }
    if (site) { const p = el('p'); const a = el('a', '', t('site_s')); a.href = site; p.appendChild(a); fp.appendChild(p) }
    showOcc(activeOcc(b))
  }

  // ── زينة المناسبات: نفس شريط الموقع ورسومه، والتلج في رأس السنة ──
  // The dates are the program's seasons when it sends them (b.seasons), else the
  // website's own (assets/occasions.js): the new year every 15 Dec – 8 Jan.
  const OCC_DEFAULT = {
    ramadan: [['2027-02-07', '2027-03-08'], ['2028-01-27', '2028-02-25']],
    eidFitr: [['2027-03-09', '2027-03-12'], ['2028-02-26', '2028-02-29']],
    eidAdha: [['2027-05-15', '2027-05-20'], ['2028-05-04', '2028-05-09']],
    newyear: '12-15..01-08'
  }
  const OCC_KIND = { ramadan: 'ramadan', eid_fitr: 'eidFitr', eid_adha: 'eidAdha', newyear: 'newyear', winter: 'newyear' }
  function activeOcc(b) {
    const day = isoDay(new Date())
    if (Array.isArray(b.seasons)) {
      for (const x of b.seasons) {
        const k = x && OCC_KIND[x.kind]; if (!k || x.on === false) continue
        const f = String(x.from || ''), to = String(x.to || x.from || '')
        if (/^\d{4}-\d\d-\d\d$/.test(f) && day >= f && day <= to) return { k, ar: x.ar, en: x.en }
      }
      return null
    }
    for (const k of ['ramadan', 'eidFitr', 'eidAdha', 'newyear']) {
      const r = OCC_DEFAULT[k]
      if (typeof r === 'string') { const [a, z] = r.split('..'), md = day.slice(5); if (a <= z ? (md >= a && md <= z) : (md >= a || md <= z)) return { k } }
      else if (r.some(([a, z]) => day >= a && day <= z)) return { k }
    }
    return null
  }
  const OCC_ART = {
    ramadan: '<svg viewBox="0 0 220 90" aria-hidden="true"><path class="o-string" d="M0 6 Q110 30 220 6" fill="none"/><g class="o-moonface"><path class="o-moon" d="M52 26a26 26 0 1 0 22 40A21 21 0 1 1 52 26z"/><path d="M31 45q3 3 6 0" class="o-line"/><path d="M30 57q5 4 10 0" class="o-line"/><circle cx="33" cy="52" r="2.4" class="o-cheek"/></g><g class="o-lan"><line x1="168" y1="14" x2="168" y2="26" class="o-wire"/><path d="M158 28h20l-4 7h-12z" class="o-gold"/><path d="M156 35h24l-2 30h-20z" class="o-body"/><path d="M162 38h4v24h-4zM170 38h4v24h-4z" class="o-glass"/><path d="M156 65h24l-5 6h-14z" class="o-gold"/><path d="M164 71h8l-4 8z" class="o-gold"/><circle cx="168" cy="50" r="5" class="o-flame"/></g><g class="o-st"><path d="M112 40l2 4 4.4.6-3.2 3 .8 4.4-4-2.2-4 2.2.8-4.4-3.2-3 4.4-.6z"/><circle cx="96" cy="64" r="2"/><circle cx="132" cy="70" r="1.6"/><circle cx="205" cy="48" r="1.8"/></g></svg>',
    eidFitr: '<svg viewBox="0 0 220 90" aria-hidden="true"><g class="o-bal b1"><path d="M40 62 Q36 74 42 88" class="o-str"/><ellipse cx="40" cy="38" rx="15" ry="19"/><ellipse cx="34" cy="30" rx="4" ry="6" class="o-shine"/></g><g class="o-bal b2"><path d="M68 54 Q72 70 66 88" class="o-str"/><ellipse cx="68" cy="30" rx="14" ry="18"/><ellipse cx="62" cy="23" rx="4" ry="5.5" class="o-shine"/></g><g class="o-bal b3"><path d="M94 60 Q90 74 96 88" class="o-str"/><ellipse cx="94" cy="38" rx="13" ry="17"/><ellipse cx="89" cy="31" rx="3.5" ry="5" class="o-shine"/></g><path d="M130 18a12 12 0 1 0 10 18A9.5 9.5 0 1 1 130 18z" class="o-moon"/><g class="o-st"><path d="M196 14l1.8 3.6 4 .6-2.9 2.8.7 4-3.6-1.9-3.6 1.9.7-4-2.9-2.8 4-.6z"/><circle cx="116" cy="40" r="1.8"/></g></svg>',
    eidAdha: '<svg viewBox="0 0 220 90" aria-hidden="true"><circle cx="196" cy="20" r="11" class="o-sun"/><path d="M0 78 Q55 62 110 74 T220 72 V90 H0z" class="o-grass"/><g class="o-sheep"><rect x="80" y="62" width="5" height="14" rx="2" class="o-leg"/><rect x="96" y="63" width="5" height="13" rx="2" class="o-leg"/><rect x="112" y="62" width="5" height="14" rx="2" class="o-leg"/><g class="o-wool"><circle cx="84" cy="50" r="10"/><circle cx="96" cy="44" r="10"/><circle cx="109" cy="47" r="10"/><circle cx="118" cy="55" r="10"/><circle cx="108" cy="62" r="10"/><circle cx="94" cy="63" r="10"/><circle cx="82" cy="59" r="10"/><circle cx="90" cy="53" r="10"/><circle cx="104" cy="54" r="10"/></g><ellipse cx="128" cy="47" rx="10" ry="12" class="o-head"/><circle cx="124" cy="45" r="2.4" class="o-eye"/><circle cx="132" cy="45" r="2.4" class="o-eye"/><circle cx="124.6" cy="44.4" r=".9" class="o-pupil"/><circle cx="132.6" cy="44.4" r=".9" class="o-pupil"/><path d="M118 60l8 4 8-4-8 8z" class="o-bow"/></g><path d="M40 16a11 11 0 1 0 9 17A8.5 8.5 0 1 1 40 16z" class="o-moon"/></svg>',
    newyear: '<svg viewBox="0 0 220 90" aria-hidden="true"><g class="o-tree"><path d="M110 8l20 24h-10l16 20h-11l14 19H81l14-19H84l16-20h-10z"/><rect x="105" y="71" width="10" height="9" rx="1" class="o-trunk"/></g><path class="o-star2" d="M110 0l2.4 4.8 5.3.8-3.8 3.7.9 5.3-4.8-2.5-4.8 2.5.9-5.3-3.8-3.7 5.3-.8z"/><g class="o-orn"><circle cx="104" cy="30" r="2.8" class="f0"/><circle cx="117" cy="42" r="2.8" class="f1"/><circle cx="99" cy="50" r="2.8" class="f2"/><circle cx="121" cy="60" r="2.8" class="f3"/><circle cx="106" cy="64" r="2.8" class="f0"/></g><g class="o-gift"><rect x="140" y="62" width="22" height="18" rx="2" class="f1"/><rect x="149" y="62" width="4" height="18" class="o-rib"/><path d="M151 62c-6-8-12-2-6 0m6 0c6-8 12-2 6 0" class="o-ribl"/></g><g class="o-gift g2"><rect x="166" y="68" width="16" height="12" rx="2" class="f2"/><rect x="172" y="68" width="4" height="12" class="o-rib"/></g><g class="o-snowman"><circle cx="44" cy="68" r="13" class="o-snow"/><circle cx="44" cy="46" r="9.5" class="o-snow"/><circle cx="41" cy="44" r="1.3" class="o-pupil"/><circle cx="47" cy="44" r="1.3" class="o-pupil"/><path d="M44 47l6 1.6-6 1z" class="o-carrot"/><path d="M33 54h22v4H33z" class="f0"/><rect x="36" y="33" width="16" height="4" rx="1" class="o-hat"/><rect x="39" y="24" width="10" height="10" rx="1" class="o-hat"/><circle cx="44" cy="64" r="1.4" class="o-pupil"/><circle cx="44" cy="71" r="1.4" class="o-pupil"/></g></svg>'
  }
  const LOGO_ACC = {
    newyear: '<svg viewBox="0 0 40 30" aria-hidden="true"><path d="M4 24 C8 8 22 0 34 8 C28 9 26 14 27 20z" fill="#d62f3f"/><rect x="1" y="21" width="30" height="7" rx="3.5" fill="#fff"/><circle cx="35" cy="9" r="4" fill="#fff"/></svg>',
    eidFitr: '<svg viewBox="0 0 24 46" aria-hidden="true"><path d="M12 25 Q9 34 13 46" fill="none" stroke="#9a7b8a" stroke-width="1"/><ellipse cx="12" cy="12" rx="10" ry="12" fill="#ff6f9a"/></svg>',
    ramadan: '<svg viewBox="0 0 20 44" aria-hidden="true"><line x1="10" y1="0" x2="10" y2="9" stroke="#c99a2e" stroke-width="1.2"/><path d="M5 9h10l-2 4H7z" fill="#e9b949"/><path d="M3.5 13h13l-1.2 17H4.7z" fill="#c0392b"/><path d="M7 15h2.4v13H7zM10.6 15H13v13h-2.4z" fill="#ffe6a6"/><path d="M3.5 30h13l-3 3.6H6.5z" fill="#e9b949"/></svg>',
    eidAdha: ''
  }
  // The pictures above are fixed text written here, never anything the clinic or a page sent.
  const svgNode = txt => { const d = new DOMParser().parseFromString(txt, 'text/html').body.firstElementChild; return document.importNode(d, true) }
  let occShown = ''
  // رجل التلج: بيقف على كارت الدخول في موسم رأس السنة بس (صاحب العيادة، ٢٩ ديسمبر)
  const SNOWMAN = '<svg viewBox="0 0 64 84" aria-hidden="true"><g class="sm-arm sm-wave"><path d="M15 50 4 38" class="sm-stick"/><path d="M7 41 3 35M7 41 1 42" class="sm-stick"/></g><g class="sm-arm"><path d="M49 50 61 44" class="sm-stick"/></g><circle cx="32" cy="64" r="18" class="sm-snow"/><circle cx="32" cy="36" r="13" class="sm-snow"/><circle cx="32" cy="59" r="1.8" class="sm-dot"/><circle cx="32" cy="67" r="1.8" class="sm-dot"/><circle cx="32" cy="75" r="1.8" class="sm-dot"/><circle cx="27.5" cy="33" r="1.7" class="sm-dot"/><circle cx="36.5" cy="33" r="1.7" class="sm-dot"/><path d="M32 37.5 41 40 32 41z" class="sm-nose"/><path d="M27 43q5 3.4 10 0" class="sm-smile"/><path d="M19.5 46.5h25v5h-25z" class="sm-scarf"/><path d="M37 50l4 11h-5l-3-10z" class="sm-scarf"/><rect x="21" y="22" width="22" height="4" rx="1.5" class="sm-hat"/><rect x="25" y="9" width="14" height="14" rx="2" class="sm-hat"/><rect x="25" y="18" width="14" height="3" class="sm-band"/></svg>'
  function showOcc(o) {
    const k = o ? o.k : '', words = o && (L === 'en' ? o.en : o.ar)
    const key = k + '|' + L + '|' + (words || '')
    if (key === occShown) return
    occShown = key
    const box = $('occ'); box.textContent = ''
    document.querySelectorAll('.logo-acc,.occ-fall,.sman').forEach(e => e.remove())
    if (k === 'newyear') SNOW.on(); else SNOW.off()
    if (k === 'newyear') document.querySelectorAll('#ask .card,#home .card').forEach(c => { const m = el('span', 'sman'); m.setAttribute('aria-hidden', 'true'); m.appendChild(svgNode(SNOWMAN)); c.appendChild(m) })
    if (!k) return
    if (LOGO_ACC[k] && !$('logo').hidden) { const a = el('span', 'logo-acc acc-' + k); a.setAttribute('aria-hidden', 'true'); a.appendChild(svgNode(LOGO_ACC[k])); $('brandb').appendChild(a) }
    let closed = false; try { closed = sessionStorage.getItem('pp_occ_x') === k } catch (e) {}
    if (closed) return
    const band = el('div', 'occ-band occ-' + k); band.setAttribute('role', 'note')
    const w = el('div', 'ow'), art = el('span', 'occ-art'); art.appendChild(svgNode(OCC_ART[k])); w.appendChild(art)
    const tx = el('span', 'occ-txt')
    const said = String(words || '').split('|')
    tx.appendChild(el('b', '', (said[0] || '').trim() || t('occ_' + k)))
    tx.appendChild(el('small', '', (said[1] || '').trim() || (pick(brand, 'name') ? t('occ_from') + pick(brand, 'name') : '')))
    w.appendChild(tx)
    const x = el('button', 'occ-x', '×'); x.type = 'button'; x.setAttribute('aria-label', t('close'))
    x.onclick = () => { try { sessionStorage.setItem('pp_occ_x', k) } catch (e) {}; band.remove() }
    w.appendChild(x); band.appendChild(w); box.appendChild(band)
    if (!reduceMo && k !== 'newyear') {
      const fall = el('div', 'occ-fall'); fall.setAttribute('aria-hidden', 'true')
      for (let i = 0; i < 22; i++) {
        const p = el('i')
        if (k === 'ramadan') { p.className = 'pf'; p.textContent = ['✦', '✧', '★'][i % 3]; p.style.cssText = 'left:' + ((i * 53) % 100) + '%;animation-delay:' + ((i % 6) * .4) + 's;animation-duration:' + (5 + (i % 5) * .7) + 's;font-size:' + (10 + (i % 4) * 4) + 'px' }
        else if (k === 'eidFitr') { p.className = 'pc c' + (i % 4); p.style.cssText = 'left:' + ((i * 53) % 100) + '%;animation-delay:' + ((i % 6) * .3) + 's;animation-duration:' + (3.5 + (i % 5) * .6) + 's' }
        else { p.className = 'pu c' + (i % 3); p.textContent = ['✿', '♥', '❀'][i % 3]; p.style.cssText = 'left:' + ((i * 41) % 100) + '%;animation-delay:' + ((i % 6) * .45) + 's;animation-duration:' + (5 + (i % 4) * .7) + 's;font-size:' + (12 + (i % 3) * 5) + 'px' }
        fall.appendChild(p)
      }
      document.body.appendChild(fall); setTimeout(() => fall.remove(), 9000)
    }
  }
  // تلج رأس السنة — the website's own snow, made smaller: it falls quietly, moves
  // away from the finger or the mouse, and settles in a thin layer on the cards.
  // One canvas that takes no taps; it stops when the tab hides; a small button
  // turns it off (remembered on this phone); never with reduced motion.
  const SNOW = (() => {
    const KEY = 'snow-off', SEL = '.card, .bar, .sec, #ad, .btn, .snow-btn'
    let cv, cx, btn, raf = 0, running = false, W = 0, H = 0, flakes = [], caps = [], lastT = 0, scanT = 0
    const P = { x: -1e4, y: -1e4, at: 0, touch: false }
    const rnd = (a, z) => a + Math.random() * (z - a)
    const isOff = () => { try { return localStorage.getItem(KEY) === '1' } catch (e) { return false } }
    const size = () => { const dpr = Math.min(2, window.devicePixelRatio || 1); W = innerWidth; H = innerHeight; cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr); cx.setTransform(dpr, 0, 0, dpr, 0, 0) }
    const count = () => W < 600 ? 14 : Math.round(Math.min(60, Math.max(24, W / 22)))
    const flake = top => ({ x: rnd(0, W), y: top ? rnd(-H, 0) : rnd(-40, -8), r: rnd(2, 5.2), vy: rnd(30, 62), vx: 0, ph: rnd(0, 6.3), sw: rnd(.6, 1.4), sticky: Math.random() < .45, rot: rnd(0, 6.3) })
    const scan = () => {
      const els = [...document.querySelectorAll(SEL)].slice(0, 80)
      caps = caps.filter(c => els.includes(c.el))
      for (const e of els) if (!caps.some(c => c.el === e)) caps.push({ el: e, max: e.matches('.btn, .snow-btn') ? 8 : 14, h: null, x0: 0, x1: 0, top: 0, vis: false })
    }
    const measure = () => {
      for (const c of caps) {
        const r = c.el.getBoundingClientRect(), ins = Math.min(14, r.height * .4)
        c.x0 = r.left + ins; c.x1 = r.right - ins; c.top = r.top
        c.vis = r.width > 36 && r.height > 0 && r.top > 2 && r.top < H + 20
        const n = Math.max(3, Math.round((c.x1 - c.x0) / 6))
        if (!c.h || c.h.length !== n) c.h = new Array(n).fill(0).map((_, i) => 4 * Math.min(1, Math.sqrt((Math.min(i, n - 1 - i) + .5) / 3)))
      }
    }
    const land = (c, x) => {
      const n = c.h.length, i = Math.max(0, Math.min(n - 1, Math.floor((x - c.x0) / (c.x1 - c.x0) * n)))
      const add = (j, v) => { if (j >= 0 && j < n) c.h[j] = Math.min(c.max * Math.min(1, Math.sqrt((Math.min(j, n - 1 - j) + .5) / 3)), c.h[j] + v) }
      add(i, 1.1); add(i - 1, .6); add(i + 1, .6); add(i - 2, .25); add(i + 2, .25)
    }
    const drawCap = c => {
      const n = c.h.length, w = (c.x1 - c.x0) / n, y = c.top
      cx.beginPath(); cx.moveTo(c.x0 - 2, y + .5)
      let px = c.x0, py = y - c.h[0]
      cx.lineTo(px, py)
      for (let i = 1; i < n; i++) { const nx = c.x0 + (i + .5) * w, ny = y - c.h[i]; cx.quadraticCurveTo(px, py, (px + nx) / 2, (py + ny) / 2); px = nx; py = ny }
      cx.quadraticCurveTo(px, py, c.x1, y - c.h[n - 1] * .5); cx.lineTo(c.x1 + 2, y + .5); cx.closePath()
      const g = cx.createLinearGradient(0, y - c.max, 0, y); g.addColorStop(0, '#fff'); g.addColorStop(.6, '#fdfeff'); g.addColorStop(1, '#dcecf5')
      cx.fillStyle = g; cx.shadowColor = 'rgba(15,92,102,.38)'; cx.shadowBlur = 7; cx.shadowOffsetY = 2; cx.fill()
      cx.shadowColor = 'transparent'; cx.strokeStyle = 'rgba(85,140,175,.9)'; cx.lineWidth = 1.3; cx.stroke()
    }
    const drawFlake = f => {
      if (f.r > 3.9) {
        cx.save(); cx.translate(f.x, f.y); cx.rotate(f.rot); cx.lineCap = 'round'; cx.beginPath()
        const Ln = f.r * 1.6
        for (let k = 0; k < 3; k++) {
          const a = k * Math.PI / 3, dx = Math.cos(a) * Ln, dy = Math.sin(a) * Ln; cx.moveTo(-dx, -dy); cx.lineTo(dx, dy)
          for (const sg of [-1, 1]) {
            const bx = dx * .55 * sg, by = dy * .55 * sg
            cx.moveTo(bx, by); cx.lineTo(bx + Math.cos(a + .6) * Ln * .35 * sg, by + Math.sin(a + .6) * Ln * .35 * sg)
            cx.moveTo(bx, by); cx.lineTo(bx + Math.cos(a - .6) * Ln * .35 * sg, by + Math.sin(a - .6) * Ln * .35 * sg)
          }
        }
        cx.strokeStyle = 'rgba(70,125,165,.75)'; cx.lineWidth = 3.2; cx.stroke(); cx.strokeStyle = '#fff'; cx.lineWidth = 1.6; cx.stroke(); cx.restore()
      } else {
        cx.beginPath(); cx.arc(f.x, f.y, f.r + 1.6, 0, 6.283); cx.fillStyle = 'rgba(90,145,185,.16)'; cx.fill()
        cx.beginPath(); cx.arc(f.x, f.y, f.r, 0, 6.283); cx.fillStyle = '#fff'; cx.fill(); cx.strokeStyle = 'rgba(75,130,170,.8)'; cx.lineWidth = 1; cx.stroke()
      }
    }
    const frame = now => {
      raf = requestAnimationFrame(frame)
      const dt = Math.min(.05, (now - (lastT || now)) / 1000); lastT = now
      if (now - scanT > 1500) { scanT = now; scan() }
      measure(); cx.clearRect(0, 0, W, H)
      for (const c of caps) if (c.vis) drawCap(c)
      const pOn = now - P.at < (P.touch ? 700 : 1800), R = P.touch ? 90 : 110, want = count()
      for (let i = flakes.length - 1; i >= 0; i--) {
        const f = flakes[i], oy = f.y
        f.ph += dt * f.sw; f.rot += dt * .4
        if (pOn) { const dx = f.x - P.x, dy = f.y - P.y, d2 = dx * dx + dy * dy; if (d2 < R * R && d2 > 1) { const d = Math.sqrt(d2), k = (1 - d / R) * 900 * dt; f.vx += dx / d * k } }
        f.vx *= Math.pow(.2, dt); f.x += (Math.sin(f.ph) * 14 + f.vx) * dt; f.y += f.vy * dt
        let gone = f.y > H + 10 || f.x < -30 || f.x > W + 30
        if (!gone && f.sticky) for (const c of caps) {
          if (!c.vis || f.x < c.x0 || f.x > c.x1) continue
          const n = c.h.length, j = Math.max(0, Math.min(n - 1, Math.floor((f.x - c.x0) / (c.x1 - c.x0) * n))), ty = c.top - c.h[j]
          if (oy < ty && f.y >= ty) { land(c, f.x); gone = true; break }
        }
        if (gone) { if (flakes.length > want) flakes.splice(i, 1); else flakes[i] = flake(false); continue }
        drawFlake(f)
      }
      while (flakes.length < want) flakes.push(flake(true))
    }
    const play = () => { if (running && !raf && !document.hidden) { lastT = 0; raf = requestAnimationFrame(frame) } }
    const pause = () => { if (raf) cancelAnimationFrame(raf); raf = 0 }
    const mv = (x, y, touch) => { P.x = x; P.y = y; P.at = performance.now(); P.touch = touch }
    const Lh = { pm: e => mv(e.clientX, e.clientY, e.pointerType !== 'mouse'), rs: () => size(), vis: () => { if (document.hidden) pause(); else play() } }
    const start = () => {
      if (running) return; running = true
      cv = el('canvas', 'snow-cv'); cv.setAttribute('aria-hidden', 'true'); cx = cv.getContext && cv.getContext('2d')
      if (!cx) { running = false; cv = null; return }
      document.body.appendChild(cv); size()
      caps = []; scan(); flakes = Array.from({ length: count() }, () => flake(true))
      addEventListener('pointermove', Lh.pm, { passive: true }); addEventListener('pointerdown', Lh.pm, { passive: true })
      addEventListener('resize', Lh.rs); document.addEventListener('visibilitychange', Lh.vis); play()
    }
    const stop = () => {
      if (!running) return; running = false; pause()
      removeEventListener('pointermove', Lh.pm); removeEventListener('pointerdown', Lh.pm); removeEventListener('resize', Lh.rs); document.removeEventListener('visibilitychange', Lh.vis)
      if (cv) cv.remove(); cv = null; flakes = []; caps = []
    }
    const ICON_ON = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 2v20M3.3 7l17.4 10M3.3 17L20.7 7M9 3.5l3 2.5 3-2.5M9 20.5l3-2.5 3 2.5"/></svg>'
    const ICON_OFF = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 2v20M3.3 7l17.4 10M3.3 17L20.7 7"/><path class="sl" d="M3 3l18 18"/></svg>'
    const paint = () => { const off = isOff(); btn.textContent = ''; btn.appendChild(svgNode(off ? ICON_OFF : ICON_ON)); btn.setAttribute('aria-pressed', String(!off)); btn.setAttribute('aria-label', t(off ? 'snow_on' : 'snow_off')); btn.title = t(off ? 'snow_on' : 'snow_off'); btn.classList.toggle('is-off', off) }
    return {
      on() {
        if (reduceMo || !window.HTMLCanvasElement) return
        if (!btn) {
          btn = el('button', 'snow-btn'); btn.type = 'button'
          btn.onclick = () => { const off = !isOff(); try { off ? localStorage.setItem(KEY, '1') : localStorage.removeItem(KEY) } catch (e) {}; paint(); off ? stop() : start() }
          document.body.appendChild(btn)
        }
        paint(); if (!isOff()) start()
      },
      off() { stop(); if (btn) { btn.remove(); btn = null } }
    }
  })()
  function render() {
    const v = $('view'); v.textContent = ''
    const info = el('div', 'bar')
    const who = el('div', 'meta'); who.appendChild(el('b', '', payload.name || ''))
    if (payload.updated) { who.appendChild(el('br')); who.appendChild(document.createTextNode(T[L].updated(payload.updated))) }
    if (opened && opened.exp) { who.appendChild(el('br')); who.appendChild(document.createTextNode(T[L].until(new Date(opened.exp * 1000 - 864e5).toLocaleDateString(t('loc'))))) }
    if (has(SK) || has(BK)) {
      const f = el('button', 'lnk', t(has(BK) ? 'forget_bio' : 'forget'))
      f.onclick = () => { forgetAll(); f.remove() }
      who.appendChild(el('br')); who.appendChild(f)
    }
    info.appendChild(who)
    const pr = el('button', 'btn small', t('print')); pr.onclick = () => print(); info.appendChild(pr)
    v.appendChild(info)
    const ab = appBar(); if (ab) v.appendChild(ab)
    const kids = Array.isArray(payload.kids) ? payload.kids : [payload]
    if (kids.some(k => k && k.vax && Array.isArray(k.vax.left))) { renderNew(v, kids); v.hidden = false; return }
    kids.forEach((k, i) => {
      const box = kids.length > 1 ? el('details', 'kid') : el('div', 'kid')
      if (kids.length > 1) { const s = el('summary', '', k.name || ''); box.appendChild(s); if (i === 0) box.open = true }
      ;(Array.isArray(k.cards) ? k.cards : []).length && box.appendChild(cards(k.cards))
      ;(Array.isArray(k.sections) ? k.sections : []).forEach(sec => box.appendChild(section(sec)))
      ;(Array.isArray(k.charts) ? k.charts : []).slice(0, 4).forEach(c => box.appendChild(chart(c)))
      if (k.reads && Array.isArray(k.reads.kinds) && k.reads.kinds.length && (KIND === 'p' || KIND === 'f')) box.appendChild(reads(k))
      if (k.ups && Array.isArray(k.ups.orders) && k.ups.orders.length && (KIND === 'p' || KIND === 'f')) box.appendChild(ups(k))
      // A report as the clinic's own page (أ-٣ب: assessments, lab results):
      // in a sandboxed frame — its own opaque origin, no reach into this page.
      if (typeof k.doc === 'string' && k.doc) {
        const f = el('iframe', 'doc'); f.setAttribute('sandbox', 'allow-scripts allow-modals')
        f.setAttribute('title', k.name || ''); f.srcdoc = (L === 'en' && typeof k.doc_en === 'string' && k.doc_en) ? k.doc_en : k.doc
        box.appendChild(f)
      }
      if (k.qa && typeof k.qa === 'object' && (KIND === 'p' || KIND === 'f')) box.appendChild(qa(k))
      if (Array.isArray(k.vx) && k.vx.length && Array.isArray(payload.asks) && payload.asks.some(a => a.t === 'vax') && (KIND === 'p' || KIND === 'f')) box.appendChild(vaxBox(k))
      if (Array.isArray(payload.asks) && payload.asks.length && (KIND === 'p' || KIND === 'f') && (payload.asks.some(a => a.t !== 'vax') || (k.reqs || []).length)) box.appendChild(asks(k))
      if (Array.isArray(k.rate) && k.rate.length && (KIND === 'p' || KIND === 'f')) box.appendChild(rate(k))
      v.appendChild(box)
    })
    v.hidden = false
  }
  // ── ط (pp-16): «ابني محتاج إيه وإمتى؟» ─────────────────────────────────
  // The answer leads: the next dose, what was missed, what comes after. Every
  // other part is one folded line, opened with a touch; nothing was taken
  // off the page, it is in order of what the family came for.
  const DAY = 864e5
  const today0 = () => { const d = new Date(); return Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()) }
  const dayOf = iso => { const m = /^(\d{4})-(\d\d)-(\d\d)/.exec(String(iso || '')); return m ? Date.UTC(+m[1], +m[2] - 1, +m[3]) : NaN }
  const dmy = iso => { const m = /^(\d{4})-(\d\d)-(\d\d)/.exec(String(iso || '')); return m ? m[3] + '/' + m[2] + '/' + m[1] : String(iso || '') }
  const dayMonth = iso => { const x = dayOf(iso); if (isNaN(x)) return ''; const d = new Date(x); return d.getUTCDate() + ' ' + t('months')[d.getUTCMonth()] }
  let curKid = 0
  function split(k) {
    const now = today0(), left = (k.vax && Array.isArray(k.vax.left) ? k.vax.left : []).filter(x => x && !isNaN(dayOf(x.at)))
    return { late: left.filter(x => dayOf(x.at) < now), up: left.filter(x => dayOf(x.at) >= now) }
  }
  function ltr(txt) { const b = el('bdi', '', txt); b.dir = 'ltr'; return b }
  function dots(x) {
    const s = el('span', 'dts'); const of = Math.min(+x.of || 0, 8)
    for (let i = 0; i < of; i++) s.appendChild(el('i', i < (+x.done || 0) ? 'on' : ''))
    return s
  }
  function doseRow(icon, x, when, cls) {
    const r = el('div', 'vrow ' + (cls || ''))
    r.appendChild(el('span', 'vic', icon))
    const m = el('div', 'vtx'); m.appendChild(el('b', '', pick(x, 'n')))
    const sm = el('small'); if (x.br) sm.appendChild(el('span', 'br', x.br))
    if (x.d && x.of) { sm.appendChild(document.createTextNode(T[L].nx_dose(x.d, x.of) + ' ')); sm.appendChild(dots(x)) }
    m.appendChild(sm); r.appendChild(m)
    r.appendChild(el('span', 'vwhen')).appendChild(ltr(when))
    return r
  }
  function nextCard(k) {
    const { late, up } = split(k)
    const wrap = el('div', 'nxw')
    if (up.length) {
      const x = up[0], n = Math.round((dayOf(x.at) - today0()) / DAY)
      const c = el('div', 'nxh'); c.appendChild(el('div', 'nxl', t('nx_h')))
      const v = el('div', 'nxv'); v.appendChild(el('span', 'nxi', '💉'))
      const m = el('div'); m.appendChild(el('b', '', pick(x, 'n')))
      if (x.br) m.appendChild(el('span', 'br', x.br))
      if (x.d && x.of) { const sm = el('small', '', T[L].nx_dose(x.d, x.of) + ' '); sm.appendChild(dots(x)); m.appendChild(sm) }
      v.appendChild(m); c.appendChild(v)
      const d = el('div', 'nxd'); d.appendChild(el('b')).appendChild(ltr(dmy(x.at))); d.appendChild(el('span', '', T[L].rel(n)))
      c.appendChild(d); wrap.appendChild(c)
    } else if (!late.length && k.vax && k.vax.given && k.vax.given.length) {
      const c = el('div', 'nxh ok'); const v = el('div', 'nxv'); v.appendChild(el('span', 'nxi', '✅'))
      const m = el('div'); m.appendChild(el('b', '', t('ok_h'))); m.appendChild(el('small', '', t('ok_s')))
      v.appendChild(m); c.appendChild(v); wrap.appendChild(c)
    }
    if (late.length) {
      const s = el('section', 'sec late'); s.appendChild(el('h2', '', t('late_h')))
      late.slice(0, 8).forEach(x => s.appendChild(doseRow('⏰', x, T[L].late_was(dmy(x.at)), 'lt')))
      wrap.appendChild(s)
    }
    if (up.length > 1) {
      const s = el('section', 'sec'); const h = el('h2', '', t('later_h') + ' '); h.appendChild(el('span', 'cnt', String(up.length - 1)))
      s.appendChild(h); up.slice(1, 8).forEach(x => s.appendChild(doseRow('💉', x, dmy(x.at)))); wrap.appendChild(s)
    }
    return wrap
  }
  function givenBox(k) {
    const g = k.vax && Array.isArray(k.vax.given) ? k.vax.given : []
    if (!g.length) return null
    const s = el('section', 'sec gvn'); s.appendChild(el('h2', '', t('gv_h')))
    const kb = el('div', 'kbs')
    ;[[k.vax.doses, 'gv_doses'], [g.length, 'gv_vax'], [k.vax.years, 'gv_years']].forEach(([n, l]) => {
      const b = el('div', 'kb1'); b.appendChild(el('b', '', String(+n || 0))); b.appendChild(el('small', '', t(l))); kb.appendChild(b)
    })
    s.appendChild(kb)
    const gs = el('div', 'gs')
    g.slice(0, 30).forEach(x => {
      const c = el('div', 'g'); c.appendChild(el('b', '', pick(x, 'n')))
      if (Array.isArray(x.br) && x.br.length) { const bs = el('div', 'bs'); x.br.slice(0, 3).forEach(b => bs.appendChild(el('span', 'br', b))); c.appendChild(bs) }
      const gm = el('div', 'gm'); gm.appendChild(el('span', 'gn', T[L].gv_n(+x.c || 0)))
      const sm = el('small'); sm.appendChild(document.createTextNode(T[L].gv_last('') )); sm.appendChild(ltr(dmy(x.last))); gm.appendChild(sm)
      c.appendChild(gm); gs.appendChild(c)
    })
    s.appendChild(gs)
    return s
  }
  // One folded line: an icon in its box, a title, a small line, an arrow.
  // The part keeps its own heading out (the line says it already).
  function fold(cls, node, title, sub) {
    if (!node || node.tagName === 'SPAN') return null
    const h = node.querySelector('h2'); const txt = title || (h ? h.textContent : '')
    if (h && !title) h.remove()
    const m = /^(\p{Extended_Pictographic}\uFE0F?)\s*(.*)$/u.exec(txt)
    const d = el('details', 'fold ' + cls)
    const su = el('summary'); su.appendChild(el('span', 'ic', m ? m[1] : '•'))
    const tx = el('span', 'tx'); tx.appendChild(el('b', '', m ? m[2] : txt)); if (sub) tx.appendChild(el('small', '', sub))
    su.appendChild(tx); su.appendChild(el('span', 'cv')); d.appendChild(su)
    const bd = el('div', 'fbd'); bd.appendChild(node); d.appendChild(bd)
    d.addEventListener('toggle', () => { if (d.open && typeof parent !== 'undefined' && parent !== window) try { parent.postMessage('pp-size', '*') } catch (e) {} })
    return d
  }
  // ط-٦: a child the clinic follows for a specialty (heart, diabetes,
  // seizures): that follow-up is what the family needs most, so it leads —
  // the review day as a card, the doctor's warning signs open, never folded.
  const specs = k => (Array.isArray(k.sections) ? k.sections : []).filter(x => x && x.spec && !x.vx_old)
  const SPEC_READS = t => !['w', 'h', 'hc'].includes(t)
  function specBlock(k) {
    const list = specs(k); if (!list.length) return null
    const box = el('div', 'spb')
    list.filter(x => !x.warn).forEach(sec => {
      const ic = (/^(\p{Extended_Pictographic}\uFE0F?)/u.exec(pick(sec, 'title')) || [])[1] || '🩺'
      if (sec.nx && sec.nx.at && !isNaN(dayOf(sec.nx.at))) {
        const x = sec.nx, n = Math.round((dayOf(x.at) - today0()) / DAY)
        const c = el('div', 'nxh sp'); c.appendChild(el('div', 'nxl', pick(sec, 'title')))
        const v = el('div', 'nxv'); v.appendChild(el('span', 'nxi', ic))
        const m = el('div'); m.appendChild(el('b', '', pick(x, 'label')))
        const ts = pick(x, 'tests'); if (ts) m.appendChild(el('small', '', t('sp_tests') + ts))
        v.appendChild(m); c.appendChild(v)
        const d = el('div', 'nxd'); const b = d.appendChild(el('b'))
        if (x.to && !isNaN(dayOf(x.to))) b.textContent = T[L].sp_range(dmy(x.at), dmy(x.to)); else b.appendChild(ltr(dmy(x.at)))
        if (n >= 0) d.appendChild(el('span', '', T[L].rel(n)))
        c.appendChild(d)
        // the table would say the same day again: only its note, in the card
        const nt = pick(sec, 'note'); if (nt) c.appendChild(el('p', 'spnote', nt))
        box.appendChild(c)
      } else {
        const s2 = section(sec); s2.classList.add('spsec'); box.appendChild(s2)
      }
    })
    list.filter(x => x.warn).forEach(sec => { const s2 = section(sec); s2.classList.add('warn'); box.appendChild(s2) })
    return box
  }
  function kidPanel(k, many) {
    const box = el('div', 'kpan')
    const add = n => { if (n) box.appendChild(n) }
    // A specialty child: the follow-up first, and the readings the doctor
    // asked for open right under it (sending them is the family's job).
    const sp = specBlock(k), spReads = sp && k.reads && Array.isArray(k.reads.kinds) && k.reads.kinds.some(x => x && SPEC_READS(x.t)) && (KIND === 'p' || KIND === 'f')
    add(sp)
    if (spReads) { const r = reads(k); r.classList.add('spread'); add(r) }
    // The next appointment is the other «when»: right under the next dose,
    // before what was missed.
    const nx = nextCard(k), rest = (Array.isArray(k.cards) ? k.cards : []).filter(c => !c.vx_old)
    if (rest.length) { const hero = nx.querySelector('.nxh'); hero ? hero.after(cards(rest)) : nx.prepend(cards(rest)) }
    add(nx)
    // A visit just had: the survey sits high, while it is fresh.
    if (Array.isArray(k.rate) && k.rate.length && (KIND === 'p' || KIND === 'f')) add(fold('fbw', rate(k), '', t('fd_rate')))
    if (k.ups && Array.isArray(k.ups.orders) && k.ups.orders.length && (KIND === 'p' || KIND === 'f')) add(fold('upw np', ups(k), '', t('fd_up')))
    add(givenBox(k))
    ;(Array.isArray(k.sections) ? k.sections : []).filter(sec => !sec.vx_old && !sec.spec).forEach(sec => add(fold('spw', section(sec), '', pick(sec, 'sub'))))
    const ch = (Array.isArray(k.charts) ? k.charts : []).slice(0, 4)
    if (ch.length) {
      const wrap = el('div'); ch.forEach(c => wrap.appendChild(chart(c)))
      add(fold('chw', wrap, t('fd_ch'), ch.map(c => pick(c, 'title')).filter(Boolean).join(' · ')))
    }
    if (!spReads && k.reads && Array.isArray(k.reads.kinds) && k.reads.kinds.length && (KIND === 'p' || KIND === 'f')) add(fold('np', reads(k), '', t('fd_hm')))
    if (typeof k.doc === 'string' && k.doc) {
      const f = el('iframe', 'doc'); f.setAttribute('sandbox', 'allow-scripts allow-modals')
      f.setAttribute('title', k.name || ''); f.srcdoc = (L === 'en' && typeof k.doc_en === 'string' && k.doc_en) ? k.doc_en : k.doc
      add(f)
    }
    if (k.qa && typeof k.qa === 'object' && (KIND === 'p' || KIND === 'f')) add(fold('np', qa(k), '', t('fd_qa')))
    if (k.pts && typeof k.pts === 'object' && (KIND === 'p' || KIND === 'f')) add(fold('ptw', pts(k), '', T[L].pt_sub(int0(k.pts.bal), Number(k.pts.worth) > 0 ? ptNum(k.pts.worth) : 0)))
    if (Array.isArray(k.vx) && k.vx.length && Array.isArray(payload.asks) && payload.asks.some(a => a.t === 'vax') && (KIND === 'p' || KIND === 'f')) add(fold('opw np', vaxBox(k), '', t('fd_tap')))
    if (Array.isArray(payload.asks) && payload.asks.length && (KIND === 'p' || KIND === 'f') && (payload.asks.some(a => a.t !== 'vax') || (k.reqs || []).length)) add(fold('akw np', asks(k), '', t('fd_ask')))
    return box
  }
  function kidStatus(k) {
    const { late, up } = split(k)
    if (late.length) return ['lt', T[L].k_late(late.length)]
    // the nearer of the next dose and the specialty's review
    const rv = specs(k).map(x => x.nx && x.nx.at).filter(a => a && dayOf(a) >= today0()).sort()[0]
    if (rv && (!up.length || rv < up[0].at)) return ['nx', T[L].k_spec(dayMonth(rv))]
    if (up.length) return ['nx', T[L].k_next(dayMonth(up[0].at))]
    if (k.vax && k.vax.given && k.vax.given.length) return ['ok', t('k_ok')]
    return null
  }
  function renderNew(v, kids) {
    if (curKid >= kids.length) curKid = 0
    if (kids.length > 1) {
      const tabs = el('div', 'ktabs'); tabs.setAttribute('role', 'tablist')
      const pans = []
      kids.forEach((k, i) => {
        const b = el('button', 'kt'); b.type = 'button'; b.setAttribute('role', 'tab'); b.setAttribute('aria-selected', String(i === curKid))
        const nm = String(pick(k, 'name') || '')
        b.appendChild(el('span', 'av', nm.slice(0, 1) || '•'))
        const kn = el('span', 'kn'); kn.appendChild(el('b', '', (L === 'en' ? '' : k.short) || nm)); const ag = pick(k, 'age'); if (ag) kn.appendChild(el('small', '', ag))
        specs(k).filter(x => !x.warn).forEach(x => kn.appendChild(el('span', 'kspec', pick(x, 'title'))))
        b.appendChild(kn)
        const st = kidStatus(k); if (st) b.appendChild(el('span', 'ks ' + st[0], st[1]))
        b.onclick = () => { curKid = i; [...tabs.children].forEach((x, j) => x.setAttribute('aria-selected', String(j === i))); pans.forEach((p, j) => { p.hidden = j !== i }); if (parent !== window) try { parent.postMessage('pp-size', '*') } catch (e) {} }
        tabs.appendChild(b)
      })
      v.appendChild(tabs)
      kids.forEach((k, i) => { const p = kidPanel(k, true); p.hidden = i !== curKid; pans.push(p); v.appendChild(p) })
    } else {
      v.appendChild(kidPanel(kids[0], false))
    }
    v.appendChild(el('p', 'guide', t('guide')))
  }
  // Printing opens every fold, so the paper has the whole page.
  addEventListener('beforeprint', () => document.querySelectorAll('details.fold').forEach(d => { d.dataset.was = d.open ? '1' : ''; d.open = true }))
  addEventListener('afterprint', () => document.querySelectorAll('details.fold').forEach(d => { d.open = d.dataset.was === '1' }))
  // «اطلب من العيادة» (أ-٥): اللي الطفل طلبه وحالته، وزرار لكل نوع العيادة فاتحاه.
  function asks(k) {
    const s = el('section', 'sec asks')
    s.appendChild(el('h2', '', t('ask_h')))
    const label = a => pick(a, 'label')
    const byT = {}; payload.asks.forEach(a => { byT[a.t] = a })
    const mine = (Array.isArray(k.reqs) ? k.reqs : []).filter(r => byT[r.t] || r.state !== 'new')
    if (mine.length) {
      const tb = el('table'); const body = el('tbody')
      mine.slice(0, 12).forEach(r => {
        const tr = el('tr')
        tr.appendChild(el('td', '', label(r.t === 'vax' ? r : (byT[r.t] || r))))
        tr.appendChild(el('td', '', String(r.at || '')))
        // أ-١٢: a booking request is «اتحجز» with its day, or «كلّموا العيادة».
        const ST = { done: 'st_done', booked: 'st_booked', call: 'st_call', answered: 'st_answered' }
        const st = el('td'); st.appendChild(el('b', '', t(ST[r.state] || 'st_new')))
        const rn = pick(r, 'note')
        if (rn) st.appendChild(el('small', 'note', ' ' + rn))
        else if (r.state === 'done') st.appendChild(el('small', 'note', ' ' + t('st_pick')))
        // §3-ي «ادفع أونلاين»: a paid request still open.
        const ps = r.rq && asked['pay' + r.rq] ? 'wait' : r.pay
        let pb = null
        if (ps === 'ok' || ps === 'wait') st.appendChild(el('small', 'payst ' + ps, ' ' + t('pay_' + ps)))
        else if (r.rq && (ps === '' || ps === 'no') && (payload.pay || k.pay)) {
          if (ps === 'no') st.appendChild(el('small', 'payst no', ' ' + t('pay_no')))
          // its own row under the request, so the button is never squeezed into a column
          pb = el('tr', 'payrow')
          const td = el('td'); td.colSpan = 3
          const btn = el('button', 'btn small paybtn', t('pay_btn')); btn.type = 'button'
          const box = payBox(k, r); box.hidden = true
          btn.onclick = () => { box.hidden = !box.hidden; btn.setAttribute('aria-expanded', String(!box.hidden)) }
          td.appendChild(btn); td.appendChild(box); pb.appendChild(td)
        }
        tr.appendChild(st); body.appendChild(tr)
        if (pb) body.appendChild(pb)
      })
      tb.appendChild(body); s.appendChild(tb)
    }
    const waiting = new Set(mine.filter(r => r.state === 'new').map(r => r.t))
    const row = el('div', 'askrow')
    const msg = el('p', 'note askmsg')
    const notes = el('ul', 'asknotes')
    payload.asks.filter(a => a.t !== 'vax').forEach(a => {
      const b = el('button', 'btn small ghost', label(a))
      const id = (k.k || '') + a.t
      if (waiting.has(a.t) || asked[id]) b.disabled = true
      b.onclick = async () => {
        b.disabled = true; msg.textContent = ''
        try {
          const r = await fetch('/api/' + KIND + '/' + ID + '/req', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ check: CHECK, t: a.t, k: k.k || '' }) })
          const j = await r.json().catch(() => ({}))
          if (r.ok) { asked[id] = 1; msg.textContent = t(j.dup ? 'ask_dup' : a.t === 'appt' ? 'ask_sent_appt' : 'ask_sent'); return }
          msg.textContent = t(r.status === 429 && j.error === 'too_many' ? 'ask_many' : r.status === 401 || r.status === 404 ? 'ask_again' : 'ask_fail')
          if (r.status !== 429) b.disabled = false
        } catch (e) { msg.textContent = t('ask_fail'); b.disabled = false }
      }
      row.appendChild(b)
      const n = pick(a, 'note'); if (n) notes.appendChild(el('li', '', n))
    })
    // The buttons in one even grid, the price notes together under them — so
    // nothing sits between two buttons.
    if (row.children.length) { s.appendChild(row); s.appendChild(msg) }
    if (notes.children.length) s.appendChild(notes)
    return s
  }
  // §3-ي: المبلغ، وعنوان إنستاباي/رقم المحفظة بزرار نسخ، والكود، ورقم العملية.
  // البرنامج عمره ما بيأكد الدفع لوحده: «دفعت» بيستنى حد في العيادة.
  function payBox(k, r) {
    const P = payload.pay || k.pay || {}
    const box = el('div', 'paybox')
    box.appendChild(el('h3', '', t('pay_h')))
    box.appendChild(el('p', 'payamt', t('pay_amount').replace('{n}', String(r.price))))
    const copyLine = (label, value) => {
      const line = el('div', 'payline')
      line.appendChild(el('span', 'paylab', label))
      const v = el('bdi', 'payval', value); v.dir = 'ltr'; line.appendChild(v)
      const c = el('button', 'btn small ghost', t('pay_copy'))
      c.type = 'button'
      c.onclick = async () => { try { await navigator.clipboard.writeText(value); c.textContent = t('pay_copied') } catch (e) {} }
      line.appendChild(c)
      return line
    }
    const methods = (Array.isArray(P.methods) ? P.methods : []).filter(m => m === 'instapay' || m === 'wallet')
    methods.forEach(m => box.appendChild(copyLine(t(m === 'instapay' ? 'pay_insta' : 'pay_wallet'), String(P[m] || ''))))
    if (P.name) box.appendChild(el('p', 'note', t('pay_to').replace('{n}', P.name)))
    box.appendChild(el('p', 'note paycode', t('pay_code')))
    box.appendChild(copyLine(t('pay_code_l'), String(r.code || '')))
    const form = el('div', 'payform')
    const how = el('label', 'hmf'); how.appendChild(el('span', '', t('pay_how')))
    const sel = el('select')
    methods.forEach(m => { const o = el('option', '', t(m === 'instapay' ? 'pay_insta' : 'pay_wallet')); o.value = m; sel.appendChild(o) })
    how.appendChild(sel)
    const refL = el('label', 'hmf'); refL.appendChild(el('span', '', t('pay_ref')))
    const ref = el('input'); ref.maxLength = 40; ref.dir = 'ltr'; ref.autocomplete = 'off'; ref.placeholder = t('pay_ref_ph')
    refL.appendChild(ref)
    form.appendChild(how); form.appendChild(refL)
    box.appendChild(form)
    const go = el('button', 'btn small', t('pay_send')); go.type = 'button'
    const msg = el('p', 'note askmsg')
    go.onclick = async () => {
      const v = ref.value.replace(/\s+/g, ' ').trim()
      if (!/^[A-Za-z0-9 #._\/-]{3,40}$/.test(v)) { msg.textContent = t('pay_bad_ref'); return }
      go.disabled = true; msg.textContent = ''
      try {
        const res = await fetch('/api/' + KIND + '/' + ID + '/pay', { method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ check: CHECK, k: k.k || '', rq: r.rq, m: sel.value, ref: v }) })
        if (res.ok) { asked['pay' + r.rq] = 1; msg.textContent = t('pay_sent'); form.remove(); go.remove(); return }
        const j = await res.json().catch(() => ({}))
        msg.textContent = t(j.error === 'bad ref' ? 'pay_bad_ref' : res.status === 401 || res.status === 404 ? 'ask_again' : 'pay_fail')
      } catch (e) { msg.textContent = t('pay_fail') }
      go.disabled = false
    }
    box.appendChild(go); box.appendChild(msg)
    box.appendChild(el('p', 'note', t('pay_note')))
    return box
  }
  // «💡 تطعيمات مناسبة للسن» (أ-٩): اقتراحات البرنامج نفسها، وجنب كل تطعيم
  // «اسأل العيادة». مفيش رسالة بتطلع للأهل لوحدها: الرد من حد في العيادة.
  function vaxBox(k) {
    const s = el('section', 'sec vx')
    const first = String(pick(k, 'name') || k.name || '').split(' ')[0]
    s.appendChild(el('h2', '', t('vx_h').replace('{n}', first)))
    s.appendChild(el('p', 'note', t('vx_note')))
    const waiting = new Set((Array.isArray(k.reqs) ? k.reqs : []).filter(r => r.t === 'vax' && r.state === 'new').map(r => Number(r.v)))
    const list = el('div', 'vxlist')
    k.vx.slice(0, 4).forEach(x => {
      if (!x || typeof x.v !== 'number') return
      const card = el('div', 'vxcard')
      const head = el('div', 'vxhead')
      head.appendChild(el('b', '', pick(x, 'n') || x.n || ''))
      card.appendChild(head)
      const line = pick(x, 'line'); if (line) card.appendChild(el('p', 'note', line))
      const brands = (L === 'en' && Array.isArray(x.brands_en) ? x.brands_en : x.brands) || []
      if (brands.length) card.appendChild(el('p', 'note vxbr', t('vx_brands') + ' ' + brands.slice(0, 3).join('، ')))
      const msg = el('p', 'note askmsg')
      const id = (k.k || '') + 'vax' + x.v
      const b = el('button', 'btn small ghost', t('vx_ask'))
      if (waiting.has(x.v) || asked[id]) { b.disabled = true; msg.textContent = t('vx_waiting') }
      b.onclick = async () => {
        b.disabled = true; msg.textContent = ''
        try {
          const r = await fetch('/api/' + KIND + '/' + ID + '/req', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ check: CHECK, t: 'vax', v: x.v, k: k.k || '' }) })
          const j = await r.json().catch(() => ({}))
          if (r.ok) { asked[id] = 1; msg.textContent = t(j.dup ? 'vx_waiting' : 'vx_sent'); return }
          msg.textContent = t(r.status === 429 && j.error === 'too_many' ? 'ask_many' : r.status === 401 || r.status === 404 ? 'ask_again' : 'ask_fail')
          if (r.status !== 429) b.disabled = false
        } catch (e) { msg.textContent = t('ask_fail'); b.disabled = false }
      }
      card.appendChild(b); card.appendChild(msg)
      list.appendChild(card)
    })
    s.appendChild(list)
    return s
  }
  // «📏 قياس من البيت» (أ-١١): اليوم والأرقام اللي العيادة طالباها، وزرار «ابعت».
  // القياس مابيدخلش ملف الطفل غير لما حد في العيادة يأكده، والصفحة بتقول ده.
  function reads(k) {
    const s = el('section', 'sec hm')
    s.appendChild(el('h2', '', t('hm_h')))
    // أ-١٦: أوقات السكر — هنا جوه الصفحة نفسها (الصفحة مابتشوفش ثوابت الـ Worker).
    const SUGAR_TYPES = ['gf', 'gl', 'gd', 'gb', 'gn']
    const SEIZURE_TYPES = ['zc', 'zm', 'zr']
    const kinds = k.reads.kinds.filter(x => x && ['w', 'h', 'hc', 'sp', ...SUGAR_TYPES, ...SEIZURE_TYPES].includes(x.t)).slice(0, 12)
    const sugarOnly = kinds.length > 0 && kinds.every(x => SUGAR_TYPES.includes(x.t))
    const seizureOnly = kinds.length > 0 && kinds.every(x => SEIZURE_TYPES.includes(x.t))
    const sxk = k.reads.kinds.find(x => x && x.t === 'sx' && Array.isArray(x.items))
    s.appendChild(el('p', 'note', t(kinds.some(x => ['w', 'h', 'hc'].includes(x.t)) ? 'hm_note' : sugarOnly ? 'hm_note_sugar' : seizureOnly ? 'hm_note_sz' : 'hm_note_heart')))
    const form = el('div', 'hmrow')
    const today = new Date(); const iso = d => d.toISOString().slice(0, 10)
    const day = el('input'); day.type = 'date'; day.max = iso(new Date(today.getTime() + 86400000)); day.min = iso(new Date(today.getTime() - 60 * 86400000)); day.value = iso(today); day.dir = 'ltr'
    const dl = el('label', 'hmf day'); dl.appendChild(el('span', '', t('hm_day'))); dl.appendChild(day); form.appendChild(dl)
    const boxes = {}
    kinds.forEach(x => {
      // أ-١٧: «اتدّى دوا الإنقاذ» علامة، مش رقم.
      if (x.tick) {
        const lab = el('label', 'hmf hmtick1'); const c = el('input'); c.type = 'checkbox'; boxes[x.t] = c
        lab.appendChild(c); lab.appendChild(el('span', '', pick(x, 'label'))); form.appendChild(lab); return
      }
      const lab = el('label', 'hmf'); lab.appendChild(el('span', '', pick(x, 'label') + ' (' + pick(x, 'unit') + ')'))
      const i = el('input'); i.type = 'number'; const whole = x.t === 'sp' || x.t === 'zc' || SUGAR_TYPES.includes(x.t); i.inputMode = whole ? 'numeric' : 'decimal'; i.step = x.t === 'w' ? '0.01' : whole ? '1' : '0.1'; i.min = String(x.min); i.max = String(x.max); i.dir = 'ltr'
      boxes[x.t] = i; lab.appendChild(i); form.appendChild(lab)
    })
    s.appendChild(form)
    // أ-١٢: علامات طفل القلب — خانة لكل علامة، واللي ماتعلّمتش مابتتبعتش.
    const ticks = {}
    if (sxk) {
      const fs = el('fieldset', 'hmsx'); fs.appendChild(el('legend', '', pick(sxk, 'label')))
      sxk.items.slice(0, 12).forEach(it => {
        const l = el('label', 'hmtick'); const c = el('input'); c.type = 'checkbox'; ticks[it.c] = c
        l.appendChild(c); l.appendChild(el('span', '', pick(it, 'label'))); fs.appendChild(l)
      })
      s.appendChild(fs)
    }
    const msg = el('p', 'note askmsg')
    const b = el('button', 'btn small', t('hm_send'))
    b.onclick = async () => {
      msg.textContent = ''
      const body = { check: CHECK, k: k.k || '', d: day.value }
      let any = false, bad = false
      kinds.forEach(x => {
        if (x.tick) { if (boxes[x.t].checked) { body[x.t] = 1; any = true } return }
        const v = String(boxes[x.t].value || '').replace(',', '.').trim()
        if (!v) return
        const n = Number(v)
        if (!Number.isFinite(n) || n < x.min || n > x.max) { bad = true; return }
        body[x.t] = n; any = true
      })
      const sx = Object.keys(ticks).filter(c => ticks[c].checked)
      if (sx.length) { body.sx = sx; any = true }
      if (bad) { msg.textContent = t('hm_bad'); return }
      if (!any) { msg.textContent = t('hm_empty'); return }
      b.disabled = true
      try {
        const r = await fetch('/api/' + KIND + '/' + ID + '/read', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
        const j = await r.json().catch(() => ({}))
        if (r.ok) {
          msg.textContent = t(sx.length && k.reads.warn ? 'hm_sx_warn' : kinds.some(x => ['w', 'h', 'hc'].includes(x.t)) ? 'hm_sent' : sugarOnly ? 'hm_sent_sugar' : seizureOnly ? 'hm_sent_sz' : 'ask_sent')
          kinds.forEach(x => { if (x.tick) boxes[x.t].checked = false; else boxes[x.t].value = '' }); Object.values(ticks).forEach(c => { c.checked = false }); b.disabled = false; return
        }
        msg.textContent = t(r.status === 429 && (j.error === 'too_many' || j.error === 'too_many_today') ? 'hm_many' : r.status === 400 && j.error === 'bad reading' ? 'hm_bad' : r.status === 401 || r.status === 404 ? 'ask_again' : 'ask_fail')
        b.disabled = r.status === 429
      } catch (e) { msg.textContent = t('ask_fail'); b.disabled = false }
    }
    const act = el('div', 'hmact'); act.appendChild(b); s.appendChild(act); s.appendChild(msg)
    const mine = Array.isArray(k.reads.mine) ? k.reads.mine.slice(0, 10) : []
    if (mine.length) {
      const name = {}; kinds.forEach(x => { name[x.t] = x })
      const tb = el('table'); const body = el('tbody')
      mine.forEach(r => {
        const tr = el('tr')
        const dd = el('td', 'nw', String(r.d || '')); dd.dir = 'ltr'; tr.appendChild(dd)
        // Each measurement stays whole on a phone, one under the other if it must.
        const vt = el('td')
        ;(Array.isArray(r.v) ? r.v : []).filter(p => Array.isArray(p) && num(p[1])).forEach(p => {
          const x = name[p[0]]
          if (x && x.tick) { vt.appendChild(el('span', 'part', pick(x, 'label') + ' ✓')); return }
          // The number and its unit in their own left-to-right run, or «58 mg/dL» turns round in Arabic.
          // A Latin unit (kg, mg/dL) stays with its number in one left-to-right run; an Arabic one follows it in the line.
          const u = x ? pick(x, 'unit') : ''
          vt.appendChild(el('span', 'part', x ? pick(x, 'label') + ' ' + (/^[A-Za-z%/]/.test(u) ? '\u2066' + r2(p[1]) + ' ' + u + '\u2069' : '\u2066' + r2(p[1]) + '\u2069 ' + u) : String(r2(p[1]))))
        })
        ;(Array.isArray(pick(r, 'sx')) ? pick(r, 'sx') : []).slice(0, 12).forEach(n => vt.appendChild(el('span', 'part sx', String(n))))
        tr.appendChild(vt)
        const st = el('td'); st.appendChild(el('b', '', t(r.state === 'accepted' ? 'hm_ok' : r.state === 'rejected' ? 'hm_no' : 'hm_wait')))
        tr.appendChild(st); body.appendChild(tr)
      })
      tb.appendChild(body); s.appendChild(tb)
    }
    return s
  }
  // «📎 مطلوب للطفل» (أ-٨): التحاليل والأشعة اللي الدكتور طلبها تتعمل برّه، وجنب كل
  // واحد مفتوح «ارفع النتيجة». الصورة بتتصغّر والملف بيتشفّر هنا على الموبايل بمفتاح
  // جوّه الصفحة المتشفّرة، فالـ Worker بيشيله من غير ما يقدر يقراه.
  function ups(k) {
    const s = el('section', 'sec up')
    s.appendChild(el('h2', '', t('up_h')))
    s.appendChild(el('p', 'note', t('up_note')))
    const MAX = 3 * 1024 * 1024
    let keyP = null
    const sealKey = () => keyP || (keyP = crypto.subtle.importKey('raw', Uint8Array.from(atob(String(k.ups.key || '')), c => c.charCodeAt(0)), 'AES-GCM', false, ['encrypt']))
    const b64 = buf => { const u = new Uint8Array(buf); let out = ''; for (let i = 0; i < u.length; i += 0x8000) out += String.fromCharCode.apply(null, u.subarray(i, i + 0x8000)); return btoa(out) }
    // A photo on a phone is often 4000 px and several MB: drawn again at
    // 1800 px at most, as JPEG, it is a few hundred KB and still readable.
    const shrink = async file => {
      const img = await createImageBitmap(file)
      const r = Math.min(1, 1800 / Math.max(img.width, img.height))
      const c = document.createElement('canvas'); c.width = Math.round(img.width * r); c.height = Math.round(img.height * r)
      c.getContext('2d').drawImage(img, 0, 0, c.width, c.height)
      for (const q of [0.82, 0.65, 0.5]) {
        const blob = await new Promise(res => c.toBlob(res, 'image/jpeg', q))
        if (blob && blob.size <= MAX) return { mt: 'image/jpeg', buf: await blob.arrayBuffer() }
      }
      return null
    }
    const prepare = async file => {
      if (file.type === 'application/pdf') return file.size <= MAX ? { mt: 'application/pdf', buf: await file.arrayBuffer() } : null
      if (/^image\//.test(file.type)) return shrink(file)
      return null
    }
    const list = el('div', 'uplist')
    k.ups.orders.filter(o => o && /^[0-9a-f]{16}$/.test(String(o.o || ''))).slice(0, 12).forEach(o => {
      const row = el('div', 'uprow')
      const what = el('div', 'upwhat')
      what.appendChild(el('b', '', (o.kind === 'imaging' ? '🩻 ' : o.kind === 'cgm' ? '🩸 ' : '🧪 ') + pick(o, 'name')))
      const bits = []
      const by = pick(o, 'by'); if (by) bits.push(by)
      if (o.on) bits.push('\u2066' + String(o.on) + '\u2069')
      if (o.place) bits.push(String(o.place))
      // Each piece stays whole (a date never breaks in two); the line wraps between them.
      if (bits.length) { const sm = el('small', 'note'); bits.forEach((b, i) => { if (i) sm.appendChild(document.createTextNode(' · ')); sm.appendChild(el('span', 'nw', b)) }); what.appendChild(sm) }
      // أ-١٦: a standing line says what to send, in a line that wraps.
      const note = pick(o, 'note'); if (note) what.appendChild(el('small', 'note upnote', String(note).slice(0, 200)))
      row.appendChild(what)
      const st = el('b', 'upst ' + (o.state === 'seen' ? 'ok' : o.state === 'sent' ? 'wait' : ''), t(o.state === 'seen' ? 'up_seen' : o.state === 'sent' ? 'up_sent' : 'up_open'))
      row.appendChild(st)
      const msg = el('p', 'note askmsg')
      if (o.open && o.state !== 'seen') {
        const lab = el('label', 'btn small upbtn', '📎 ' + t('up_btn'))
        const inp = el('input'); inp.type = 'file'; inp.accept = 'image/*,application/pdf'; inp.multiple = true
        lab.appendChild(inp)
        inp.onchange = async () => {
          const files = Array.from(inp.files || []).slice(0, 8)
          inp.value = ''
          if (!files.length) return
          lab.classList.add('busy')
          try {
            const key = await sealKey()
            for (let i = 0; i < files.length; i++) {
              msg.textContent = t('up_going').replace('{n}', i + 1).replace('{of}', files.length)
              const f = await prepare(files[i]).catch(() => null)
              if (!f) { msg.textContent = t('up_bad'); return }
              const iv = crypto.getRandomValues(new Uint8Array(12))
              const ct = await crypto.subtle.encrypt({ name: 'AES-GCM', iv, additionalData: new TextEncoder().encode('pp-up:' + o.o) }, key, f.buf)
              const r = await fetch('/api/' + KIND + '/' + ID + '/up', { method: 'POST', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ check: CHECK, k: k.k || '', o: o.o, n: i + 1, of: files.length, mt: f.mt, iv: b64(iv), ct: b64(ct) }) })
              const j = await r.json().catch(() => ({}))
              if (!r.ok) {
                msg.textContent = t(r.status === 429 ? 'up_many' : r.status === 413 || (r.status === 400 && j.error === 'bad file') ? 'up_bad' : r.status === 401 || r.status === 404 ? 'ask_again' : 'ask_fail')
                return
              }
            }
            st.textContent = t('up_sent'); st.className = 'upst wait'
            msg.textContent = t('up_done')
          } catch (e) { msg.textContent = t('ask_fail') } finally { lab.classList.remove('busy') }
        }
        row.appendChild(lab)
      }
      row.appendChild(msg)
      list.appendChild(row)
    })
    s.appendChild(list)
    return s
  }
  // «💬 اسأل الدكتور» (أ-١٣): سؤال واحد مفتوح للطفل، بيتشفّر هنا على الموبايل بمفتاح
  // جوّه الصفحة المتشفّرة، والرد بيظهر هنا. مش شات، ومش للطوارئ.
  function qa(k) {
    const Q = k.qa
    const s = el('section', 'sec qa')
    s.appendChild(el('h2', '', t('qa_h')))
    const list = Array.isArray(Q.list) ? Q.list.slice(0, 8) : []
    const day = d => d ? '\u2066' + String(d) + '\u2069' : ''
    list.forEach(r => {
      const box = el('div', 'qaitem')
      const q = el('p', 'qaq'); q.appendChild(el('b', '', t('qa_you') + ' ')); q.appendChild(document.createTextNode(String(r.q || '')))
      q.appendChild(el('small', 'note', ' · ' + day(r.at))); box.appendChild(q)
      if (r.state === 'new') box.appendChild(el('p', 'qast wait', t('qa_wait')))
      else if (r.state === 'answered' || r.state === 'see') {
        const a = el('div', 'qaa')
        const who = pick(r, 'by')
        a.appendChild(el('b', '', (who || t('qa_doc')) + ' ')); a.appendChild(el('small', 'note', day(r.on)))
        if (r.state === 'see') a.appendChild(el('p', 'qasee', t(Q.book ? 'qa_see_book' : 'qa_see')))
        if (r.a) a.appendChild(el('p', 'qatext', String(r.a)))
        box.appendChild(a)
      } else box.appendChild(el('p', 'qast call', t('st_call')))
      s.appendChild(box)
    })
    if (Q.open) {
      s.appendChild(el('p', 'qawarn', t('qa_warn')))
      const ta = el('textarea', 'qain'); ta.maxLength = 500; ta.rows = 4; ta.placeholder = t('qa_ph')
      ta.setAttribute('aria-label', t('qa_h'))
      const foot = el('div', 'qafoot')
      const count = el('small', 'note', '\u20660 / 500\u2069')
      const send = el('button', 'btn small', t('qa_send'))
      const msg = el('p', 'note askmsg')
      ta.oninput = () => { count.textContent = '\u2066' + ta.value.length + ' / 500\u2069' }
      let keyP = null
      const sealKey = () => keyP || (keyP = crypto.subtle.importKey('raw', Uint8Array.from(atob(String(Q.key || '')), c => c.charCodeAt(0)), 'AES-GCM', false, ['encrypt']))
      const b64 = u => { let out = ''; for (let i = 0; i < u.length; i += 0x8000) out += String.fromCharCode.apply(null, u.subarray(i, i + 0x8000)); return btoa(out) }
      send.onclick = async () => {
        const text = ta.value.trim().slice(0, 500)
        if (!text) { msg.textContent = t('qa_empty'); return }
        send.disabled = true; msg.textContent = ''
        try {
          const iv = crypto.getRandomValues(new Uint8Array(12))
          const ct = new Uint8Array(await crypto.subtle.encrypt({ name: 'AES-GCM', iv, additionalData: new TextEncoder().encode('pp-ask:' + Q.t) }, await sealKey(), new TextEncoder().encode(text)))
          const r = await fetch('/api/' + KIND + '/' + ID + '/ask', { method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ check: CHECK, k: Q.t, iv: b64(iv), ct: b64(ct) }) })
          const j = await r.json().catch(() => ({}))
          if (r.ok) { ta.value = ''; ta.disabled = true; count.textContent = ''; msg.textContent = t(j.dup ? 'qa_dup' : 'qa_sent'); return }
          msg.textContent = t(r.status === 429 ? 'qa_many' : r.status === 401 || r.status === 404 ? 'ask_again' : 'ask_fail')
          if (r.status !== 429) send.disabled = false
        } catch (e) { msg.textContent = t('ask_fail'); send.disabled = false }
      }
      foot.appendChild(send); foot.appendChild(count)
      s.appendChild(ta); s.appendChild(foot); s.appendChild(msg)
    }
    return s
  }
  // «⭐ قيّم الزيارة» (أ-٦): زرار لكل زيارة استبيانها لسه مفتوح، بيفتح صفحة التقييم
  // على نفس العنوان. الكود جوّه الصفحة المتشفّرة بس، فمش محتاج لينك لوحده.
  function rate(k) {
    const s = el('section', 'sec rate')
    s.appendChild(el('h2', '', t('rate_h')))
    const row = el('div', 'askrow')
    k.rate.slice(0, 6).forEach(r => {
      if (!r || !/^[A-Za-z0-9_-]{8,64}$/.test(String(r.t || ''))) return
      const u = pick(r, 'u')
      // The day is wrapped left to right (U+2066 … U+2069), so 2026-12-21 does
      // not come out as 21-12-2026 in an Arabic line.
      const day = r.d ? '\u2066' + String(r.d) + '\u2069' : ''
      const a = el('a', 'btn small', t('rate_btn') + ' ' + day + (u ? ' · ' + u : ''))
      a.href = '/rate/?t=' + encodeURIComponent(r.t)
      row.appendChild(a)
    })
    if (!row.children.length) return el('span')
    s.appendChild(row); s.appendChild(el('p', 'note', t('rate_note')))
    return s
  }
  function cards(list) {
    const g = el('div', 'cards')
    // Each part of a value («11 كجم · 2026-11-20») stays whole, and a date
    // reads left to right, so it does not break in the middle on a phone.
    list.slice(0, 12).forEach(c => {
      const d = el('div', 'stat'); d.appendChild(el('small', '', pick(c, 'label')))
      const b = el('b')
      String(pick(c, 'value')).split(' · ').forEach((part, i) => {
        if (i) b.appendChild(document.createTextNode(' · '))
        const sp = el('span', 'part', part); if (/^[0-9:\- ]+$/.test(part)) sp.dir = 'ltr'; b.appendChild(sp)
      })
      d.appendChild(b); g.appendChild(d)
    })
    return g
  }
  // أ-١٠ منحنى النمو: الأرقام جاية من البرنامج (utils/growth_series)، والصفحة
  // بترسمها بنفسها SVG عنصر عنصر — مفيش HTML جاي من برّه بيتحط في الصفحة.
  const SVGNS = 'http://www.w3.org/2000/svg'
  const sv = (tag, a, txt) => { const e = document.createElementNS(SVGNS, tag); Object.keys(a || {}).forEach(k => e.setAttribute(k, String(a[k]))); if (txt != null) e.textContent = txt; return e }
  const num = v => typeof v === 'number' && isFinite(v)
  const nice = x => { const p = Math.pow(10, Math.floor(Math.log10(x))); const f = x / p; return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 5 ? 5 : 10) * p }
  const r2 = v => +(+v).toFixed(2)
  function chart(c) {
    const xs = (Array.isArray(c.x) ? c.x : []).filter(num).slice(0, 400)
    const lines = (Array.isArray(c.lines) ? c.lines : []).filter(l => Array.isArray(l) && Array.isArray(l[1]) && l[1].length === xs.length && l[1].every(num)).slice(0, 7)
    if (xs.length < 2 || !lines.length) return el('span')
    const inside = (Array.isArray(c.pts) ? c.pts : []).filter(p => Array.isArray(p) && num(p[0]) && num(p[1]) && p[0] >= 0).slice(0, 400).sort((a, b) => a[0] - b[0])
    // The family's own readings the clinic has not confirmed yet (أ-١١):
    // another colour, apart from the child's line, and said to be for now.
    const tmp = (Array.isArray(c.tmp) ? c.tmp : []).filter(p => Array.isArray(p) && num(p[0]) && num(p[1]) && p[0] >= 0).slice(0, 12)
    const all = inside.concat(tmp)
    // The axis holds the lines and every point: a birth weight sits at 0,
    // a little before some references start.
    const x0 = Math.min(xs[0], ...all.map(p => p[0])), x1 = Math.max(xs[xs.length - 1], ...all.map(p => p[0]))
    let y0 = Infinity, y1 = -Infinity
    lines.forEach(l => l[1].forEach(v => { y0 = Math.min(y0, v); y1 = Math.max(y1, v) }))
    all.forEach(p => { y0 = Math.min(y0, p[1]); y1 = Math.max(y1, p[1]) })
    const padY = (y1 - y0) * 0.04 || 1; y0 -= padY; y1 += padY
    // On a phone the drawing is narrower, so its numbers come out readable
    // rather than shrunk to fit.
    const narrow = (window.innerWidth || 640) < 560
    const W = narrow ? 400 : 640, H = narrow ? 300 : 340, L0 = 38, R0 = 36, T0 = 14, B0 = 36
    const X = m => L0 + (m - x0) / (x1 - x0) * (W - L0 - R0)
    const Y = v => T0 + (y1 - v) / (y1 - y0) * (H - T0 - B0)
    const unit = pick(c, 'unit')
    const g = sv('svg', { viewBox: '0 0 ' + W + ' ' + H, role: 'img', 'aria-label': pick(c, 'title'), direction: 'ltr' })
    const ys = nice((y1 - y0) / 6)
    for (let i = Math.ceil(y0 / ys); i * ys <= y1; i++) {
      const v = r2(i * ys)
      g.appendChild(sv('line', { x1: L0, x2: W - R0, y1: Y(v), y2: Y(v), class: 'gl' }))
      g.appendChild(sv('text', { x: L0 - 6, y: Y(v) + 4, 'text-anchor': 'end', class: 'ax' }, String(v)))
    }
    const years = x1 > 36
    const span = x1 - x0
    const xstep = years ? (span > 120 ? 24 : 12) : (span > 18 ? 3 : span > (narrow ? 6 : 10) ? 2 : 1)
    for (let i = Math.ceil(x0 / xstep); i * xstep <= x1 + 1e-9; i++) {
      const m = i * xstep
      g.appendChild(sv('line', { x1: X(m), x2: X(m), y1: T0, y2: H - B0, class: 'gl' }))
      g.appendChild(sv('text', { x: X(m), y: H - B0 + 16, 'text-anchor': 'middle', class: 'ax' }, String(years ? r2(m / 12) : r2(m))))
    }
    g.appendChild(sv('text', { x: W - R0, y: H - 4, 'text-anchor': 'end', class: 'ax' }, t(years ? 'ch_y' : 'ch_m')))
    g.appendChild(sv('text', { x: L0, y: 10, 'text-anchor': 'start', class: 'ax' }, unit))
    lines.forEach(l => {
      const name = String(l[0] || '').slice(0, 4)
      const cls = name === 'P50' ? 'p50' : (name === 'P3' || name === 'P97') ? 'pe' : 'pm'
      g.appendChild(sv('polyline', { points: xs.map((m, i) => X(m).toFixed(1) + ',' + Y(l[1][i]).toFixed(1)).join(' '), class: 'pl ' + cls }))
      g.appendChild(sv('text', { x: W - R0 + 4, y: Y(l[1][l[1].length - 1]) + 4, class: 'ax ' + cls }, name))
    })
    if (inside.length > 1) g.appendChild(sv('polyline', { points: inside.map(p => X(p[0]).toFixed(1) + ',' + Y(p[1]).toFixed(1)).join(' '), class: 'kidl' }))
    inside.forEach(p => {
      // A home measurement the clinic confirmed (أ-١١) is a square, so it is
      // never mistaken for one the clinic took.
      const cx = X(p[0]), cy = Y(p[1])
      const d = p[3] === 'home'
        ? sv('rect', { x: (cx - 4).toFixed(1), y: (cy - 4).toFixed(1), width: 8, height: 8, class: 'dot home' })
        : sv('circle', { cx: cx.toFixed(1), cy: cy.toFixed(1), r: 4.5, class: p[3] === 'birth' ? 'dot birth' : 'dot' })
      d.appendChild(sv('title', {}, String(p[2] || '') + ' · ' + r2(p[1]) + ' ' + unit))
      g.appendChild(d)
    })
    tmp.forEach(p => {
      const cx = X(p[0]), cy = Y(p[1]), r = 6
      const d = sv('polygon', { points: [[cx, cy - r], [cx + r, cy], [cx, cy + r], [cx - r, cy]].map(q => q[0].toFixed(1) + ',' + q[1].toFixed(1)).join(' '), class: 'dot tmp' })
      d.appendChild(sv('title', {}, String(p[2] || '') + ' · ' + r2(p[1]) + ' ' + unit + ' · ' + t('ch_tmp_t')))
      g.appendChild(d)
    })
    const s = el('section', 'sec chart')
    s.appendChild(el('h2', '', pick(c, 'title')))
    const plot = el('div', 'plot'); plot.appendChild(g); s.appendChild(plot)
    let note = T[L].ch_note(String(c.ref || '').slice(0, 12))
    if (c.corrected) note += ' ' + t('ch_corr')
    if (inside.some(p => p[3] === 'birth')) note += ' ' + t('ch_birth')
    if (inside.some(p => p[3] === 'home')) note += ' ' + t('ch_home')
    s.appendChild(el('p', 'note', note))
    if (tmp.length) {
      const k = el('p', 'note tmpkey'); k.appendChild(el('span', 'sw', '◆')); k.appendChild(document.createTextNode(' ' + t('ch_tmp')))
      s.appendChild(k)
    }
    if (all.length) {
      const d = el('details', 'reads'); d.appendChild(el('summary', '', t('ch_reads') + ' (' + all.length + ')'))
      const tb = el('table'); const body = el('tbody')
      const hd = el('tr'); hd.appendChild(el('th', '', t('ch_date'))); hd.appendChild(el('th', '', t('ch_val'))); body.appendChild(hd)
      tmp.slice().reverse().forEach(p => { const tr = el('tr', 'tmp'); tr.appendChild(el('td', '', '\u2066' + String(p[2] || '') + '\u2069')); tr.appendChild(el('td', '', r2(p[1]) + ' ' + unit + ' · ' + t('ch_tmp_t'))); body.appendChild(tr) })
      inside.slice().reverse().forEach(p => { const tr = el('tr'); tr.appendChild(el('td', '', '\u2066' + String(p[2] || '') + '\u2069')); tr.appendChild(el('td', '', r2(p[1]) + ' ' + unit)); body.appendChild(tr) })
      tb.appendChild(body); d.appendChild(tb); s.appendChild(d)
    }
    return s
  }
  // ن-٤ «🎁 نقاط الولاء»: the balance big, what it is worth, what runs out
  // soon, the next reward with a bar, the rewards, and how it was earned.
  // Everything here is text the program worked out; nothing is sent back.
  function ptNum(v) { const n = Number(v); return isFinite(n) ? n.toLocaleString(t('loc'), { maximumFractionDigits: 2 }) : '' }
  function int0(v) { const n = Math.floor(Number(v)); return isFinite(n) && n > 0 ? n : 0 }
  function pts(k) {
    const P = k.pts, bal = int0(P.bal), worth = Number(P.worth) > 0 ? ptNum(P.worth) : ''
    const s = el('section', 'sec pts'); s.appendChild(el('h2', '', t('pt_h')))
    const hero = el('div', 'pthero'), big = el('div', 'ptbig')
    big.appendChild(el('b', '', ptNum(bal))); big.appendChild(el('span', '', T[L].pt_w(bal))); hero.appendChild(big)
    const side = el('div', 'ptside')
    if (worth) side.appendChild(el('b', '', T[L].pt_worth(worth)))
    if (P.fam) side.appendChild(el('small', '', t('pt_fam')))
    hero.appendChild(side); s.appendChild(hero)
    if (int0(P.soon) && P.soon_by && !isNaN(dayOf(P.soon_by))) s.appendChild(el('p', 'ptsoon', T[L].pt_soon(int0(P.soon), dmy(P.soon_by))))
    const nx = P.next
    if (nx && typeof nx === 'object' && int0(nx.cost)) {
      const box = el('div', 'ptnx'), top = el('div', 'ptnxt')
      top.appendChild(el('span', 'ptic', String(nx.ic || '🎁')))
      const m = el('div', 'ptnxm'); m.appendChild(el('small', '', t('pt_nx'))); m.appendChild(el('b', '', L === 'en' ? (nx.en || nx.ar || '') : (nx.ar || '')))
      top.appendChild(m); top.appendChild(el('span', 'ptleft', T[L].pt_left(int0(nx.left)))); box.appendChild(top)
      const bar = el('div', 'ptbar'), fill = el('i'); fill.style.width = Math.min(100, Math.round(bal * 100 / int0(nx.cost))) + '%'
      bar.appendChild(fill); bar.setAttribute('role', 'progressbar'); bar.setAttribute('aria-valuemin', '0')
      bar.setAttribute('aria-valuemax', String(int0(nx.cost))); bar.setAttribute('aria-valuenow', String(Math.min(bal, int0(nx.cost))))
      box.appendChild(bar); s.appendChild(box)
    }
    const rw = (Array.isArray(P.rw) ? P.rw : []).filter(r => r && int0(r.cost)).slice(0, 8)
    if (rw.length) {
      s.appendChild(el('h3', 'pth3', t('pt_rw')))
      const ul = el('ul', 'ptrw')
      rw.forEach(r => {
        const li = el('li', r.can ? 'can' : r.maxed ? 'maxed' : '')
        li.appendChild(el('span', 'ptic', String(r.ic || '🎁')))
        const m = el('div', 'ptrwm'); m.appendChild(el('b', '', L === 'en' ? (r.en || r.ar || '') : (r.ar || '')))
        if (r.can) m.appendChild(el('small', 'ok', t('pt_can'))); else if (r.maxed) m.appendChild(el('small', '', t('pt_maxed')))
        li.appendChild(m); li.appendChild(el('span', 'ptcost', T[L].pt_n(int0(r.cost)))); ul.appendChild(li)
      })
      s.appendChild(ul)
      if (rw.some(r => r.can)) s.appendChild(el('p', 'note', t('pt_use')))
    }
    const H = P.how && typeof P.how === 'object' ? P.how : null
    if (H) {
      const d = el('details', 'pthow'); d.appendChild(el('summary', '', t('pt_how')))
      const ul = el('ul')
      const line = txt => ul.appendChild(el('li', '', txt))
      if (Number(H.pm) > 0) line(T[L].pt_how_m(ptNum(H.unit), Number(H.pm)))
      if (Number(H.pv) > 0) line(T[L].pt_how_v(Number(H.pv)))
      if (int0(H.days)) line(T[L].pt_how_d(int0(H.days)))
      const ul2 = el('ul', 'ptsum')
      const sum = txt => ul2.appendChild(el('li', '', txt))
      sum(T[L].pt_from_m(int0(H.money))); if (int0(H.vax)) sum(T[L].pt_from_v(int0(H.vax), int0(H.doses))); if (int0(H.used)) sum(T[L].pt_used(int0(H.used)))
      d.appendChild(ul); d.appendChild(ul2); s.appendChild(d)
    }
    return s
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
  async function doOpen(secret, auto, bio) {
    $('go').disabled = true; say('opening')
    try {
      const subtle = crypto.subtle
      const d = await ppDerive(subtle, ID, KEY, secret, meta.salt, meta.it)
      const r = await fetch('/api/' + KIND + '/' + ID + '/open', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ check: d.check, lang: L, s: SRC, again: auto ? 1 : 0 }) })
      const j = await r.json().catch(() => ({}))
      if (r.status === 401) {
        if (auto) { try { localStorage.removeItem(bio ? BK : SK) } catch (e) {}; if (bio) $('bio').hidden = true; $('msg').textContent = ''; lastMsg = null }
        else { lastMsg = null; $('msg').textContent = t('bad') + ' ' + T[L].left(j.left == null ? '' : j.left); $('msg').className = 'msg err' }
        $('go').disabled = false; return
      }
      if (r.status === 429) { if (j.day) say('day', true); else say('many', true, j.minutes || 15); $('go').disabled = false; return }
      if (r.status === 404) { say('gone', true); return }
      if (r.status === 403 && j.need === 'wa') {
        if (DEVT) { DEVT = ''; try { localStorage.removeItem(DK) } catch (e) {} }
        waMode = { secret, check: d.check }
        $('dobw').hidden = true; $('phw').hidden = true; $('cdw').hidden = true; $('bio').hidden = true
        $('remember').parentNode.style.display = 'none'; $('wcw').hidden = false; $('go').textContent = t('wa_go')
        if (j.many) say('wa_many', true); else say(j.send === 'desk' ? 'wa_desk' : 'wa_sent')
        $('go').disabled = false; try { $('wc').focus() } catch (e) {}
        return
      }
      if (!r.ok) { say('fail', true); $('go').disabled = false; return }
      let o
      try { o = await ppDecrypt(subtle, ID, d.wrapKey, j) } catch (e) { say('tamper', true); return }
      try {
        if (has(BK)) localStorage.removeItem(SK)
        else if ($('remember').checked) await keep(SK, secret); else localStorage.removeItem(SK)
        if (APPABLE) await keep(KK, KEY)
      } catch (e) {}
      CHECK = d.check
      if (APPABLE && APP && !appCounted) {
        appCounted = true; stat('app')
        // آيفون مابيقولش إمتى الصفحة اتحفظت: أول فتحة من الأيقونة هي اللي بتتعد.
        if (IOS && !has('pp_inst_' + KIND + ID)) { stat('install'); try { localStorage.setItem('pp_inst_' + KIND + ID, '1') } catch (e) {} }
      }
      // بعد فتح بالإيد: «تفتح المرة الجاية بالبصمة؟» — مش للكود، ومش لو قال «مش دلوقتي» من قريب.
      let later = 0; try { later = parseInt(localStorage.getItem(BN) || '0', 10) } catch (e) {}
      if (APPABLE && !auto && meta && meta.mode !== 'code' && !has(BK) && Date.now() - later > 30 * 864e5 && await bioPossible()) bioPending = secret
      show(j, o)
    } catch (e) { say('fail', true); $('go').disabled = false }
  }

  for (let i = 1; i <= 31; i++) $('d').add(new Option(String(i), String(i).padStart(2, '0')))
  for (let i = 1; i <= 12; i++) $('mo').add(new Option(String(i), String(i).padStart(2, '0')))
  const Y = new Date().getFullYear(); for (let y = Y; y >= Y - 25; y--) $('y').add(new Option(String(y), String(y)))
  fetch('/api/brand').then(r => r.json()).then(b => { brand = b || {}; renderBrand(); appHead() }).catch(() => appHead())

  ;(async () => {
  if (!['p', 'f', 'c', 'rx', 'r'].includes(KIND)) { $('ask').hidden = true; $('home').hidden = false; applyLang(); return }
  applyLang()
  // من الأيقونة الصفحة بتتفتح من غير الجزء اللي بعد #: المفتاح المحفوظ (متشفّر).
  if (!/^[0-9a-f]{32}$/.test(KEY)) KEY = await load(KK)
  if (!/^[0-9a-f]{32}$/.test(KEY)) { say('badlink', true); $('go').disabled = true; return }
  $('go').disabled = true
  const saved = has(SK) ? await load(SK) : ''
  if (has(DK)) DEVT = await load(DK)
  if (saved) $('remember').checked = true
  fetch('/api/' + KIND + '/' + ID + '/meta').then(r => r.status === 404 ? { gone: 1 } : r.json()).then(x => {
    if (x.gone) { say('gone', true); try { localStorage.removeItem(SK) } catch (e) {}; return }
    meta = x
    $('phw').hidden = x.mode !== 'dob_phone'; $('cdw').hidden = x.mode !== 'code'; $('dobw').hidden = x.mode === 'code'
    $('go').disabled = false; applyLang()
    { const sc = saveCard(); if (sc) { sc.classList.add('onask'); $('ask').appendChild(sc) } }
    if (APPABLE && x.mode !== 'code' && has(BK)) { $('bio').hidden = false; $('remember').parentNode.style.display = 'none' }
    if (saved && !has(BK)) doOpen(saved, true)
  }).catch(() => say('fail', true))
  $('bio').onclick = () => openBio()
  $('go').onclick = async () => {
    if (!meta) return
    if (waMode) {
      const c = digits($('wc').value); if (c.length !== 6) { say('need6', true); return }
      $('go').disabled = true
      try {
        const r = await fetch('/api/' + KIND + '/' + ID + '/code', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ check: waMode.check, code: c }) })
        const j = await r.json().catch(() => ({}))
        if (r.ok && j.dev) {
          DEVT = j.dev; await keep(DK, DEVT)
          const w = waMode; waMode = null
          $('wcw').hidden = true; $('wc').value = ''; $('go').textContent = t('go'); $('remember').parentNode.style.display = ''
          $('dobw').hidden = meta.mode === 'code'; $('phw').hidden = meta.mode !== 'dob_phone'; $('cdw').hidden = meta.mode !== 'code'
          doOpen(w.secret, false); return
        }
        if (r.status === 410 || (r.status === 401 && j.left === 0)) {
          waMode = null; $('wcw').hidden = true; $('go').textContent = t('go'); $('remember').parentNode.style.display = ''
          $('dobw').hidden = meta.mode === 'code'; $('phw').hidden = meta.mode !== 'dob_phone'; $('cdw').hidden = meta.mode !== 'code'
          say('wa_exp', true)
        } else if (r.status === 401 && j.error === 'badcode') say('wa_bad', true, j.left)
        else if (r.status === 429) say('many', true, j.minutes || 15)
        else say('fail', true)
      } catch (e) { say('fail', true) }
      $('go').disabled = false; return
    }
    if (meta.mode === 'code') { const c = digits($('cd').value); if (c.length !== 6) { say('need6', true); return } doOpen('code:' + c, false); return }
    const dob = $('y').value && $('mo').value && $('d').value ? $('y').value + '-' + $('mo').value + '-' + $('d').value : ''
    if (!dob) { say('pick', true); return }
    if (meta.mode === 'dob') { doOpen(dob, false); return }
    const p4 = digits($('p4').value)
    if (p4.length !== 4) { say('need4', true); return }
    doOpen(dob + '|' + p4, false)
  }
  })()
}

export const VIEWER = `<!DOCTYPE html><html lang="ar" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="theme-color" content="#ffffff" media="(prefers-color-scheme: light)">
<meta name="theme-color" content="#0d1b1f" media="(prefers-color-scheme: dark)">
<meta name="color-scheme" content="light dark">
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
#p4,#cd,#wc{font-size:22px;letter-spacing:.4em;text-align:center;direction:ltr;font-weight:700}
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
.btn.bio{background:#fff;color:var(--brand);border:1.5px solid var(--brand)}
.btn.alt{background:#fff;color:var(--brand);border:1.5px solid var(--brand)}
.appbar{display:flex;flex-direction:column;gap:8px;background:#fff;border:1px solid var(--line);border-radius:14px;padding:10px 12px;margin:0 0 12px}
.appbar>.btn{align-self:flex-start}
.bioask{display:flex;flex-wrap:wrap;align-items:center;gap:8px 12px;font-size:14px}
.bioask>span{flex:1 1 180px;font-weight:600}.bioact{display:inline-flex;align-items:center;gap:14px}
.bmsg{margin:0;font-size:13px;color:var(--muted)}
details.savecard.onask{background:var(--card,#fff);border:1px solid var(--line);border-radius:14px;padding:10px 12px;margin:12px 0 0}
details.savecard>summary{list-style:none;display:flex;align-items:center;justify-content:space-between;gap:8px;cursor:pointer;min-height:32px}
details.savecard>summary::-webkit-details-marker{display:none}
details.savecard>summary b{font-size:14.5px;color:var(--hd,var(--ink))}
.svfold{font-size:12.5px;font-weight:700;color:var(--teal-2,var(--brand));border:1px solid var(--line);border-radius:99px;padding:1px 10px}
details.savecard[open]>.apphelp{margin-top:6px;animation:svopen .3s ease-out}
@keyframes svopen{from{opacity:0;transform:translateY(-4px)}}
@media (prefers-reduced-motion: reduce){details.savecard[open]>.apphelp{animation:none}}
.svwhy{color:var(--muted);font-size:13px;margin:0 0 6px!important}
.apphelp{font-size:14px;line-height:1.7;position:relative}.apphelp ol{margin:0;padding-inline-start:22px}.apphelp p{margin:0}
.apphelp .arrow{position:fixed;bottom:6px;left:50%;z-index:9;width:44px;height:44px;margin-left:-22px;display:grid;place-items:center;border-radius:50%;background:var(--brand);color:#fff;font-size:22px;box-shadow:0 4px 14px rgba(0,0,0,.25);animation:ppbob 1.2s ease-in-out infinite}
@keyframes ppbob{50%{transform:translateY(6px)}}
@media (prefers-reduced-motion:reduce){.apphelp .arrow{animation:none}}
@media print{.appbar,#bio{display:none!important}}
.kid{display:block;margin-bottom:12px}details.kid>summary{background:#fff;border-radius:12px;padding:10px 14px;font-weight:800;cursor:pointer;box-shadow:0 2px 8px rgba(15,47,69,.06)}
.doc{display:block;width:100%;height:80vh;border:1px solid #d8dde2;border-radius:12px;background:#fff;margin:8px 0}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:8px;margin:8px 0}
.stat .part{display:inline-block;white-space:nowrap}.stat{background:#fff;border:1px solid var(--line);border-radius:12px;padding:10px 12px}.stat small{display:block;color:var(--muted);font-size:12px}.stat b{font-size:18px}
.sec{background:#fff;border-radius:14px;box-shadow:0 2px 10px rgba(15,47,69,.06);padding:12px 14px;margin:10px 0;overflow-x:auto}
.sec h2{font-size:16px;margin:0 0 8px}
.sec table{width:100%;border-collapse:collapse;font-size:14px}.sec td{border-top:1px solid var(--line);padding:7px 6px;vertical-align:top}
.sec .note{color:var(--muted);font-size:12.5px;margin:8px 0 0}
.chart .plot{width:100%}.chart svg{display:block;width:100%;height:auto;max-height:420px}
.chart .gl{stroke:#e8edf1;stroke-width:1}.chart .ax{fill:#6c7a89;font-size:11px;font-family:inherit}
.chart .pl{fill:none;stroke-width:1.3}.chart .pm{stroke:#9fb3c8}.chart .pe{stroke:#e0896f;stroke-dasharray:5 4}.chart .p50{stroke:#3d7a5a;stroke-width:2}
.chart text.pm{fill:#7b8fa4;stroke:none}.chart text.pe{fill:#c8664a;stroke:none}.chart text.p50{fill:#3d7a5a;stroke:none;font-weight:700}
.chart .kidl{fill:none;stroke:var(--brand);stroke-width:2.4}.chart .dot{fill:var(--brand);stroke:#fff;stroke-width:1.5}.chart .dot.birth{fill:#fff;stroke:var(--brand);stroke-width:2}.chart .dot.tmp{fill:#f59e0b;stroke:#fff;stroke-width:1.5}.uplist{display:grid;gap:10px}.uprow{display:grid;grid-template-columns:1fr auto;gap:6px 12px;align-items:center;border:1px solid var(--line);border-radius:12px;padding:10px 12px}.upwhat{display:grid;gap:2px;min-width:0}.upwhat small{display:block}.upst{font-size:.85rem;white-space:nowrap;color:var(--muted);align-self:start;margin-top:3px}.upwhat .nw{white-space:nowrap}.upst.wait{color:#b45309}.upst.ok{color:var(--brand)}.upbtn{grid-column:1/-1;justify-self:start;position:relative;overflow:hidden;cursor:pointer}.upbtn input{position:absolute;inset:0;opacity:0;cursor:pointer}.upbtn.busy{opacity:.6;pointer-events:none}.uprow .askmsg{grid-column:1/-1;margin:0}.uprow .askmsg:empty{display:none}.asks td:nth-child(2){white-space:nowrap}.asks .payrow td{padding-top:0}.asks .paybtn{width:auto;padding:9px 18px;white-space:nowrap}.payst{display:block;font-weight:700}.payst.wait{color:#b45309}.payst.ok{color:#15803d}.payst.no{color:#b91c1c}.paybox{border:1px dashed #0a5e78;border-radius:14px;padding:14px;background:#f0f9ff;display:grid;gap:10px;margin-top:10px;max-width:560px}.paybox[hidden]{display:none}.paybox h3{margin:0;font-size:16px}.payamt{margin:0;font-weight:800;font-size:18px}.payline{display:grid;grid-template-columns:78px minmax(0,1fr) auto;align-items:center;gap:10px;min-height:44px}.payline .paylab{color:var(--muted,#64748b);font-size:14px}.payline .payval{font-weight:700;font-size:16px;overflow-wrap:anywhere;text-align:start}.payline .btn.small{padding:7px 14px;min-width:64px}.paybox .note{margin:0}.payform{display:grid;grid-template-columns:1fr 1fr;gap:10px;align-items:end}.payform .hmf{display:grid;gap:6px;margin:0}.payform select,.payform input{font:inherit;font-size:16px;border:1px solid var(--line,#e2e8f0);border-radius:10px;padding:0 12px;height:46px;box-sizing:border-box;width:100%;background:var(--card,#fff);color:inherit}.paybox .payform .hmf{display:grid;grid-template-columns:minmax(0,1fr);justify-content:stretch;gap:6px;margin:0;flex:none;min-width:0}.paybox .payform .hmf select,.paybox .payform .hmf input{width:100%;max-width:none}@media (max-width:559px){.payform{grid-template-columns:1fr}.payline{grid-template-columns:minmax(0,1fr) auto;row-gap:2px;min-height:0}.payline .paylab{grid-column:1/-1;font-size:13px}}.paybox>.btn.small{width:100%;padding:11px 12px}.chart .tmpkey .sw{color:#f59e0b}.chart tr.tmp td{color:#b45309}
.chart .reads{margin-top:8px;font-size:13.5px}.chart .reads summary{cursor:pointer;color:var(--muted)}.chart th{text-align:start;color:var(--muted);font-weight:600;padding:6px}
.hmrow{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin-top:10px}.hmsx{border:1px solid var(--line,#e2e8f0);border-radius:12px;padding:8px 12px 10px;margin:10px 0 0;display:grid;gap:6px}.hmsx legend{padding:0 6px;font-weight:700;font-size:14px}.hmtick{display:flex;gap:10px;align-items:center;font-size:15px;min-height:36px;cursor:pointer}.hmtick input{width:20px;height:20px;flex:none;margin:0}.part.sx{color:#b45309}.hmf{display:flex;flex-direction:column;justify-content:flex-end;gap:4px;font-size:13px;color:var(--muted,#64748b)}.hmf input{font:inherit;font-size:16px;color:inherit;background:var(--card,#fff);border:1px solid var(--line,#e2e8f0);border-radius:10px;padding:10px 12px;min-height:44px;width:100%;box-sizing:border-box}.hmf.hmtick1{flex-direction:row;justify-content:flex-start;align-items:center;gap:10px;font-size:15px;color:inherit;cursor:pointer;align-self:end;min-height:44px}.hmf.hmtick1 input{width:20px;height:20px;min-height:0;padding:0;flex:none;margin:0}.hmact{margin-top:12px}.hm td.nw{white-space:nowrap;text-align:start}.hm td .part{display:block;white-space:nowrap}@media (max-width:559px){.hmrow{grid-template-columns:1fr 1fr}.hmf.day{grid-column:1/-1}}.hmact .btn.small{width:100%;padding:11px 12px}.hm table{margin-top:10px}.askrow{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:10px;margin-top:10px}.askrow .btn.small{width:100%;padding:11px 12px}.askmsg:empty{display:none}.asknotes{margin:10px 0 0;padding:0;list-style:none;color:var(--muted,#64748b);font-size:13px;line-height:1.7}.asknotes li{padding-inline-start:14px;position:relative}.asknotes li:before{content:'•';position:absolute;inset-inline-start:0}.vxlist{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:10px;margin-top:10px}.vxcard{border:1px solid var(--line,#e2e8f0);border-radius:14px;padding:12px 14px;display:flex;flex-direction:column;gap:6px}.vxcard .note{margin:0}.vxcard .btn.small{width:100%;padding:11px 12px;margin-top:auto}.vxhead b{font-size:16px}.vxbr{font-size:13px}
.upnote{display:block;margin-top:3px;white-space:normal;overflow-wrap:anywhere}.qaitem{border:1px solid var(--line);border-radius:12px;padding:10px 12px;margin:0 0 10px}.qaitem p{margin:0}.qaq{white-space:pre-wrap;overflow-wrap:anywhere}
.qast{margin-top:6px!important;font-weight:700;font-size:14px}.qast.wait{color:#b45309}.qast.call{color:#b91c1c}
.qaa{margin-top:8px;padding:8px 10px;border-radius:10px;background:#f1f7f4;border-inline-start:3px solid #3d7a5a}.qatext{white-space:pre-wrap;overflow-wrap:anywhere;margin-top:4px!important}.qasee{margin-top:4px!important;font-weight:700;color:#9a3412}
.qawarn{margin:4px 0 8px;padding:8px 10px;border-radius:10px;background:#fff7ed;color:#9a3412;font-size:13.5px;font-weight:600}
.qain{display:block;width:100%;box-sizing:border-box;border:1.5px solid var(--line);border-radius:12px;padding:10px 12px;font:inherit;font-size:15px;resize:vertical;min-height:96px}
.qafoot{display:flex;align-items:center;justify-content:space-between;gap:10px;margin-top:8px}
.rate a.btn{display:block;text-align:center;text-decoration:none;box-sizing:border-box}.btn.ghost{background:#fff;color:var(--brand);border:1.5px solid var(--brand)}.btn.ghost:disabled{opacity:.45}
#ad{max-width:460px;margin:14px auto;background:#fff;border:1.5px solid var(--line);border-radius:18px;padding:16px}
#ad h2{margin:0 0 8px;font-size:16px}#hrs{list-style:none;margin:0;padding:0}#hrs li{border:1px solid var(--line);border-radius:10px;padding:6px 10px;margin-bottom:6px;font-size:14px}
#ann{background:#fff7ed;border:1px solid #fed7aa;color:#9a3412;border-radius:12px;padding:10px 12px;font-size:14px;margin:8px 0;white-space:pre-line}
#acts{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-top:10px}
#acts a{display:flex;flex-direction:column;text-decoration:none;border:1.5px solid var(--line);border-radius:12px;padding:8px 10px;color:var(--ink)}
#acts a small{color:var(--muted);font-size:11px}#acts .wa{grid-column:1/-1;background:#16a34a;color:#fff;border:0;text-align:center;font-weight:700}
#addr{font-size:12.5px;color:#475569;margin:10px 0 0}#addr a{color:var(--brand);font-weight:700}
footer{text-align:center;font-size:11px;color:#94a3b8;padding:14px 12px 26px;line-height:1.7}
.nxh{background:linear-gradient(135deg,#ecfeff,#fff);border:1.5px solid #7dd3fc;border-radius:18px;padding:12px 14px;margin:4px 0 12px;box-shadow:0 6px 18px -12px rgba(10,94,120,.45);animation:fdIn .45s ease both}
.nxl{font-size:12.5px;font-weight:800;color:#0891b2;margin-bottom:6px}
.nxv{display:flex;align-items:center;gap:12px}.nxv>div{flex:1;min-width:0}.nxv b{display:block;font-size:18px;line-height:1.35;color:var(--ink)}
.nxv small{display:flex;align-items:center;flex-wrap:wrap;gap:6px;color:#475569;font-size:13px;margin-top:3px}
.nxi{flex:0 0 46px;height:46px;border-radius:50%;background:var(--brand);color:#fff;display:flex;align-items:center;justify-content:center;font-size:22px}
.nxd{display:flex;align-items:baseline;justify-content:space-between;gap:8px;flex-wrap:wrap;margin-top:10px;padding-top:9px;border-top:1px dashed #bae6fd}
.nxd b{font-size:17px;color:var(--brand)}.nxd span{font-size:13px;font-weight:800;color:#fff;background:#0891b2;border-radius:999px;padding:2px 11px}
.nxh.ok{background:linear-gradient(135deg,#f0fdf4,#fff);border-color:#86efac}.nxh.ok .nxi{background:#16a34a}.nxh.ok b{font-size:16px}
.br{display:inline-block;background:#f0f9fc;color:var(--brand);border:1px solid #cfe8f3;border-radius:999px;padding:0 8px;font-size:12px;font-weight:700;margin:3px 0 0;margin-inline-end:4px}
.dts{display:inline-flex;gap:3px;vertical-align:middle}.dts i{width:8px;height:8px;border-radius:50%;background:#dbeef6;display:inline-block}.dts i.on{background:var(--brand)}
.vrow{display:flex;align-items:center;gap:10px;padding:8px 2px;border-top:1px solid var(--line)}.vrow:first-of-type{border-top:0}
.vic{flex:0 0 auto;font-size:18px}.vtx{flex:1;min-width:0}.vtx b{display:block;font-size:14.5px}.vtx small{display:flex;align-items:center;flex-wrap:wrap;gap:6px;color:var(--muted);font-size:12.5px}
.vwhen{flex:0 0 auto;font-size:13px;font-weight:700;color:var(--brand)}.sec.late{border:1.5px solid #fed7aa;background:#fffaf5}.sec.late h2{color:#c2410c}.vrow.lt .vwhen{color:#c2410c}
.cnt{display:inline-block;background:#e0f2fe;color:var(--brand);border-radius:999px;padding:0 9px;font-size:13px}
.kbs{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin:4px 0 10px}.kb1{background:#f0f9fc;border-radius:12px;padding:8px;text-align:center}.kb1 b{display:block;font-size:20px;color:var(--brand);line-height:1.2}.kb1 small{color:var(--muted);font-size:12px}
.gs{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:8px}.g{border:1px solid var(--line);border-radius:12px;padding:8px 10px}.g>b{display:block;font-size:14px}
.gm{display:flex;justify-content:space-between;align-items:baseline;gap:6px;flex-wrap:wrap;margin-top:4px}.gn{font-weight:800;color:#15803d;font-size:13px}.gm small{color:var(--muted);font-size:11.5px}
.fold{background:#fff;border:1px solid #e2e8f0;border-radius:14px;margin:10px 0;overflow:hidden;box-shadow:0 4px 14px -10px rgba(2,45,59,.35)}
.fold>summary{list-style:none;cursor:pointer;display:flex;align-items:center;gap:12px;padding:11px 13px;-webkit-tap-highlight-color:transparent;transition:background .2s}
.fold>summary::-webkit-details-marker{display:none}.fold>summary:active{filter:brightness(.96)}
.fold>summary .ic{flex:0 0 38px;height:38px;border-radius:11px;display:flex;align-items:center;justify-content:center;font-size:19px;background:#f0f9fc}
.fold>summary .tx{flex:1;min-width:0}.fold>summary .tx b{display:block;font-size:14.5px;line-height:1.4}.fold>summary .tx small{display:block;font-size:12px;color:#64748b;margin-top:1px}
.fold>summary .cv{flex:0 0 9px;width:9px;height:9px;border:solid currentColor;border-width:0 2.5px 2.5px 0;transform:translateY(-3px) rotate(45deg);transition:transform .3s;margin:0 4px;opacity:.7}
.fold[open]>summary .cv{transform:translateY(2px) rotate(-135deg)}
.fold>.fbd{padding:2px 12px 12px}.fold[open]>.fbd{animation:fdIn .35s ease both}.fold .fbd>.sec{box-shadow:none;padding:4px 0;margin:0}
.fbw{border-color:#fde68a}.fbw>summary{background:#fffbeb;color:#92400e}.fbw>summary .ic{background:#fef3c7}.fbw>summary .tx small{color:#a16207}
.opw{border-color:#e9d5ff}.opw>summary{background:#faf5ff;color:#6d28d9}.opw>summary .ic{background:#f3e8ff}
.upw{border-color:#bae6fd}.upw>summary{background:#f0f9ff;color:#075985}
.ktabs{display:flex;flex-direction:column;gap:7px;margin:0 0 12px}
.kt{display:flex;align-items:center;gap:10px;width:100%;font:inherit;text-align:start;background:#fff;border:1.5px solid #dbeef6;border-radius:14px;padding:8px 10px;cursor:pointer;color:var(--ink);-webkit-tap-highlight-color:transparent;transition:background .2s,border-color .2s,box-shadow .2s,transform .15s}
.kt:active{transform:scale(.985)}.kt[aria-selected=true]{background:#f0f9fc;border-color:var(--brand);box-shadow:0 6px 16px -10px rgba(10,94,120,.6)}
.kt .av{flex:0 0 36px;width:36px;height:36px;border-radius:50%;background:#e0f2fe;color:var(--brand);display:flex;align-items:center;justify-content:center;font-weight:800;font-size:16px;transition:background .2s,color .2s}
.kt[aria-selected=true] .av{background:var(--brand);color:#fff}
.kn{flex:1;min-width:0}.kn b{display:block;font-size:15px;line-height:1.35}.kn small{display:block;font-size:12px;color:#64748b}
.ks{flex:0 0 auto;max-width:44%;font-size:12px;font-weight:800;border-radius:999px;padding:3px 10px;text-align:center;line-height:1.5}
.ks.nx{background:#e0f2fe;color:#0a5e78}.ks.lt{background:#ffedd5;color:#c2410c}.ks.ok{background:#dcfce7;color:#15803d}
.nxh.sp{background:linear-gradient(135deg,#fff1f2,#fff);border-color:#fda4af}.nxh.sp .nxl{color:#be123c}.nxh.sp .nxi{background:#fff;border:1.5px solid #fda4af}.nxh.sp .nxd{border-top-color:#fecdd3}.nxh.sp .nxd b{color:#9f1239}.nxh.sp .nxd span{background:#e11d48}
.spnote{margin:8px 0 0;font-size:12.5px;color:#9f1239}.spb .sec.spsec{border-inline-start:4px solid #fda4af}.sec.warn{border:1.5px solid #fecaca;background:#fef2f2}.sec.warn h2{color:#b91c1c}.sec.warn td{border-top-color:#fecaca;font-weight:600}
.sec.spread{border-inline-start:4px solid #7dd3fc}.kspec{display:inline-block;margin-top:2px;margin-inline-end:6px;font-size:11.5px;font-weight:700;color:#be123c;background:#fff1f2;border-radius:999px;padding:0 8px}
.ptw{border-color:#fcd34d}.ptw>summary{background:linear-gradient(135deg,#fffbeb,#fff)}.ptw>summary .ic{background:#fef3c7}.ptw>summary .tx small{color:#92400e;font-weight:700}
.pthero{display:flex;align-items:center;gap:14px;flex-wrap:wrap;margin:6px 0 10px}.ptbig{display:flex;flex-direction:column;align-items:center;justify-content:center;min-width:96px;padding:10px 14px;border-radius:16px;background:linear-gradient(135deg,#f59e0b,#fbbf24);color:#fff;box-shadow:0 8px 20px -12px rgba(180,83,9,.8)}
.ptbig b{font-size:34px;line-height:1.05;font-weight:900}.ptbig span{font-size:13px;font-weight:700}.ptside{flex:1;min-width:160px;display:grid;gap:4px}.ptside b{font-size:15.5px;color:#92400e}.ptside small{font-size:12.5px;color:var(--muted)}
.ptsoon{margin:0 0 10px;padding:8px 11px;border-radius:11px;background:#fff7ed;color:#c2410c;font-size:13.5px;font-weight:700}
.ptnx{border:1px solid #fde68a;border-radius:14px;padding:10px 12px;margin:0 0 12px;background:#fffdf5}.ptnxt{display:flex;align-items:center;gap:10px}.ptnxm{flex:1;min-width:0}.ptnxm small{display:block;font-size:12px;color:var(--muted)}.ptnxm b{display:block;font-size:14.5px}
.ptleft{flex:0 0 auto;font-size:12.5px;font-weight:800;color:#92400e;background:#fef3c7;border-radius:999px;padding:2px 10px;white-space:nowrap}
.ptbar{height:9px;border-radius:999px;background:#fef3c7;overflow:hidden;margin-top:9px}.ptbar i{display:block;height:100%;border-radius:999px;background:linear-gradient(90deg,#f59e0b,#fbbf24);transition:width .6s ease}
.ptic{flex:0 0 34px;width:34px;height:34px;border-radius:10px;background:#fef3c7;display:flex;align-items:center;justify-content:center;font-size:18px}
.pth3{margin:4px 0 6px;font-size:14px;color:var(--ink)}.ptrw{list-style:none;margin:0;padding:0;display:grid;gap:7px}.ptrw li{display:flex;align-items:center;gap:10px;border:1px solid var(--line);border-radius:12px;padding:8px 10px}
.ptrw li.can{border-color:#86efac;background:#f0fdf4}.ptrw li.maxed{opacity:.55}.ptrwm{flex:1;min-width:0}.ptrwm b{display:block;font-size:14px;line-height:1.4}.ptrwm small{display:block;font-size:12px;color:var(--muted)}.ptrwm small.ok{color:#15803d;font-weight:700}
.ptcost{flex:0 0 auto;font-size:12.5px;font-weight:800;color:#92400e;white-space:nowrap}.pthow{margin-top:10px;border-top:1px solid var(--line);padding-top:8px}.pthow summary{cursor:pointer;font-weight:700;font-size:13.5px;color:var(--brand)}
.pthow ul{margin:8px 0 0;padding-inline-start:18px;font-size:13px;line-height:1.7}.pthow ul.ptsum{list-style:none;padding:8px 10px;border-radius:10px;background:#f8fafc}
.kpan{animation:fdIn .35s ease both}.guide{font-size:12px;color:var(--muted);text-align:center;margin:14px 6px}
@keyframes fdIn{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:none}}
@media (prefers-reduced-motion:reduce){.nxh,.kpan,.fold[open]>.fbd{animation:none!important}.fold>summary .cv,.kt,.ptbar i{transition:none}}
@media print{.fold.np,.ktabs{display:none!important}.fold{box-shadow:none;break-inside:avoid}.fold>summary .cv{display:none}}
@media print{.hero,#lang,.bar .btn,.lnk,#ad,.safe,footer,.asks,.vx,.rate{display:none}#view{margin:0}body{background:#fff}.chart{break-inside:avoid;box-shadow:none;border:1px solid #d8dde2}.chart .reads{display:none}}

/* ── شكل الموقع (pp-20): نفس ألوان موقع العيادة وخطوطه، نهاري وليلي ── */
:root{color-scheme:light;--teal:#0f5c66;--teal-2:#137784;--green:#7bbf3f;--green-d:#4f9a2a;--mint:#eef7ea;--gold:#e9b949;
  --brand:var(--teal-2);--ink:#17323a;--muted:#5d7178;--line:#e1ebe6;--bg:#f4f8f6;--card:#fff;--hd:var(--teal);--lk:var(--teal-2);--r:18px;--sh:0 10px 30px rgba(15,92,102,.08)}
body{font:16px/1.75 "Tajawal","Cairo",system-ui,'Segoe UI',Tahoma,sans-serif;background:var(--bg);color:var(--ink)}
h1,h2,h3,.card h2,.sec h2,#ad h2{font-family:"Cairo",system-ui,sans-serif;color:var(--hd)}
a{color:var(--lk)}
.offer{background:linear-gradient(90deg,var(--teal),var(--teal-2));color:#fff;font-size:.92rem;position:relative;overflow:hidden}
.offer-in{display:flex;align-items:center;justify-content:center;flex-wrap:wrap;gap:.35rem .7rem;padding:.45rem 2.6rem;text-align:center;line-height:1.5;max-width:1180px;margin:0 auto}
.offer-tag{display:inline-block;background:var(--gold);color:#3b2c06;border-radius:99px;padding:.05rem .65rem;font:800 .74rem/1.7 "Cairo",sans-serif;white-space:nowrap}
.offer-txt{font-weight:700}
.offer-btn{display:inline-flex;align-items:center;min-height:32px;background:#fff;color:var(--teal);border-radius:99px;padding:.1rem .85rem;font:700 .8rem "Cairo",sans-serif;white-space:nowrap;text-decoration:none}
.offer-x{position:absolute;inset-inline-end:10px;top:50%;transform:translateY(-50%);background:rgba(255,255,255,.18);border:0;color:inherit;border-radius:99px;width:30px;height:30px;font-size:18px;line-height:1;cursor:pointer}
.offer.anim{animation:offerin .55s cubic-bezier(.2,.7,.2,1) both}
.offer.anim::after{content:"";position:absolute;inset:0;pointer-events:none;background:linear-gradient(100deg,transparent 30%,rgba(255,255,255,.38) 50%,transparent 70%);transform:translateX(-110%);animation:offershine 1.4s .75s ease-out forwards}
[dir="rtl"] .offer.anim::after{transform:translateX(110%);animation-name:offershine-rtl}
@keyframes offerin{from{transform:translateY(-100%);opacity:0}}
@keyframes offershine{to{transform:translateX(110%)}}
@keyframes offershine-rtl{to{transform:translateX(-110%)}}
header.site{background:rgba(255,255,255,.94);backdrop-filter:blur(8px);-webkit-backdrop-filter:blur(8px);border-bottom:1px solid var(--line);position:sticky;top:0;z-index:20}
.hwrap{max-width:1180px;margin:0 auto;padding:.5rem 4%;display:flex;align-items:center;gap:.8rem}
.brandb{position:relative;display:flex;align-items:center;gap:.65rem;min-width:0;color:inherit;text-decoration:none;flex:1}
header.site #logo{width:auto;height:48px;max-width:150px;object-fit:contain;border-radius:12px;background:#fff;padding:3px 6px;box-shadow:none}
.cnb{display:flex;flex-direction:column;min-width:0;line-height:1.3}
header.site #cn{margin:0;font:800 1.05rem "Cairo",sans-serif;color:var(--hd);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
header.site #tag{margin:0;font-size:.8rem;color:var(--muted);opacity:1}
#docn{margin:0;font:700 .9rem "Cairo",sans-serif;color:var(--green-d)}
#logo.dk{background:none!important;padding:0}
.hact{display:flex;align-items:center;gap:.45rem;flex:none}
#lang{position:static;font:700 13px "Cairo",sans-serif;color:var(--lk);background:transparent;border:1.5px solid var(--line);border-radius:99px;padding:.3rem .9rem;min-height:38px;cursor:pointer}
.back{display:inline-flex;align-items:center;min-height:38px;border-radius:99px;padding:.25rem 1rem;background:var(--teal);color:#fff!important;font:700 13.5px "Cairo",sans-serif;text-decoration:none;white-space:nowrap}
nav.links{max-width:1180px;margin:0 auto;padding:0 4% .5rem;display:flex;gap:.4rem 1.2rem;flex-wrap:wrap;align-items:center;font:600 14.5px "Cairo",sans-serif}
nav.links a{color:var(--ink);text-decoration:none;position:relative;padding:.15rem 0}
nav.links a::after{content:"";position:absolute;inset-inline:0;bottom:-2px;height:2px;background:var(--green);transform:scaleX(0);transition:transform .25s}
nav.links a:hover::after{transform:scaleX(1)}
@media(max-width:600px){header.site #logo{height:40px}header.site #cn{font-size:.95rem}header.site #tag{display:none}.back{padding:.2rem .75rem;font-size:12.5px}
  nav.links{overflow-x:auto;flex-wrap:nowrap;scrollbar-width:none;gap:1rem;padding-bottom:.45rem}nav.links::-webkit-scrollbar{display:none}nav.links a{white-space:nowrap}}
main{padding:0 16px}
.card,#view{margin-top:22px}
.card{border:1px solid var(--line);border-radius:var(--r);box-shadow:var(--sh);background:var(--card)}
.card h2{font-size:1.2rem;margin:0 0 4px}
select,input{border-color:#cfdcd6;border-radius:12px;background:var(--card);color:var(--ink)}
select:focus,input:focus{border-color:var(--teal-2);outline:2px solid #cde6e9}
.btn{border-radius:999px;font-family:"Cairo",sans-serif;background:var(--teal);min-height:46px}
.btn.bio,.btn.alt,.btn.ghost{background:var(--card);color:var(--teal);border-color:var(--teal)}
.bar,.sec,.appbar,.stat,details.kid>summary{border-radius:var(--r)}
:focus-visible{outline:3px solid var(--gold);outline-offset:2px}
#ad{max-width:460px;margin:0 auto 16px;background:var(--card);border:1px solid var(--line);border-radius:var(--r);box-shadow:var(--sh);padding:16px 20px}
#ad h2{font-size:1.1rem;margin:0 0 8px}
#adbox{max-width:460px;margin:0 auto 14px}
/* الإعلانات: كارت واحد ظاهر، والباقي بيتقلب، والشعارات بتطلع واحد ورا التاني */
.adr{position:relative;display:grid}
.adc{grid-area:1/1;visibility:hidden;opacity:0;transform:translateY(8px);transition:opacity .5s,transform .5s,visibility 0s .5s;position:relative;overflow:hidden}
.adc.on{visibility:visible;opacity:1;transform:none;transition:opacity .5s,transform .5s}
.adc.on::after{content:"";position:absolute;inset:0;pointer-events:none;background:linear-gradient(100deg,transparent 30%,rgba(255,255,255,.45) 50%,transparent 70%);transform:translateX(110%);animation:adshine 1.4s .4s ease-out forwards}
[dir=ltr] .adc.on::after{transform:translateX(-110%);animation-name:adshine-l}
@keyframes adshine{to{transform:translateX(-110%)}}@keyframes adshine-l{to{transform:translateX(110%)}}
.adt{display:flex;align-items:center;justify-content:space-between;gap:.6rem;flex:1 1 100%}
.adl{display:flex;gap:.35rem}
.adl img{width:40px;height:40px;object-fit:contain;background:#fff;border:1px solid var(--line);border-radius:50%;padding:4px}
.adc.on .adl img{animation:adpop .5s cubic-bezier(.3,1.5,.5,1) both}
@keyframes adpop{from{transform:scale(.4);opacity:0}}
.add{display:flex;justify-content:center;gap:6px;margin-top:8px}
.add button{width:8px;height:8px;border-radius:50%;border:0;padding:0;background:var(--line);cursor:pointer}
.add button[aria-current=true]{background:var(--teal-2);width:20px;border-radius:99px}
.adrent{display:block;text-align:center;margin-top:8px;font-size:13px;font-weight:700;color:var(--teal-2);text-decoration:none}
.adrent:hover{text-decoration:underline}
@media (prefers-reduced-motion: reduce){.adc,.adc.on{transition:none}.adc.on::after{display:none}.adc.on .adl img{animation:none}}
.ocard{display:flex;align-items:center;flex-wrap:wrap;gap:.4rem .8rem;background:var(--mint);border:1px solid var(--line);border-inline-start:4px solid var(--gold);border-radius:14px;padding:.75rem 1rem}
.ocard p{margin:0;flex:1 1 220px;font-weight:700;color:var(--hd);line-height:1.6}
#hrs{list-style:none;padding:0;margin:0 0 10px}#hrs li{padding:.4rem 0;border-bottom:1px solid var(--line)}#hrs li:last-child{border-bottom:0}
footer.site{background:#0b3f46;color:#cfe3e2;padding:1.6rem 4% 1rem;margin-top:26px;font-size:.92rem;text-align:start}
footer.site a{color:#fff}
.fgrid{max-width:1180px;margin:0 auto;display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,230px),1fr));gap:1rem 2rem}
.fgrid p{margin:.2rem 0}.fname{font:800 1.05rem "Cairo",sans-serif;color:#fff}
.copy{max-width:1180px;margin:1.2rem auto 0;border-top:1px solid rgba(255,255,255,.15);padding-top:.8rem;font-size:.8rem;color:#a9c6c5}
.copy div{margin:.1rem 0}
/* زينة المناسبات: نفس شريط الموقع */
.occ-band{position:relative;overflow:hidden;color:#fff;animation:bandin .6s cubic-bezier(.2,.7,.2,1)}
.occ-band .ow{max-width:1180px;margin:0 auto;display:flex;align-items:center;gap:1rem;padding:.45rem 4%;position:relative}
.occ-art svg{width:150px;height:62px;display:block;overflow:visible}
.occ-txt{display:flex;flex-direction:column;line-height:1.45}
.occ-txt b{font:800 clamp(15px,2.3vw,20px) "Cairo",sans-serif}
.occ-txt small{opacity:.85;font-size:.85rem}
.occ-x{margin-inline-start:auto;background:rgba(255,255,255,.22);border:0;color:inherit;border-radius:99px;min-width:36px;min-height:36px;font-size:20px;cursor:pointer}
.occ-art .f0{fill:#ff7aa2}.occ-art .f1{fill:#ffd166}.occ-art .f2{fill:#5ad1c6}.occ-art .f3{fill:#9b8cff}
.occ-ramadan{background:radial-gradient(120% 140% at 80% 0%,#3b3a8f 0%,#22225e 45%,#14163d 100%)}
.occ-ramadan .o-string{stroke:#f3d27a;stroke-width:1.4}.occ-ramadan .o-moon{fill:#ffd97a}
.occ-ramadan .o-line{fill:none;stroke:#7a5a10;stroke-width:1.8;stroke-linecap:round}.occ-ramadan .o-cheek{fill:#ff9db5;opacity:.75}
.occ-ramadan .o-lan{transform-origin:168px 14px;animation:swing 3s ease-in-out infinite}.occ-ramadan .o-wire{stroke:#f3d27a;stroke-width:1.4}
.occ-ramadan .o-gold{fill:#e9b949}.occ-ramadan .o-body{fill:#c0392b}.occ-ramadan .o-glass{fill:#ffe6a6;opacity:.9}
.occ-ramadan .o-flame{fill:#fff2b0;animation:glow 1.6s ease-in-out infinite}.occ-ramadan .o-st{fill:#fff3c4;animation:twinkle 2.2s ease-in-out infinite}
.occ-eidFitr{background:linear-gradient(105deg,#ffe3ec 0%,#fff3c9 50%,#d9f6f1 100%);color:#5a1f3a}
.occ-eidFitr .o-bal{transform-box:fill-box;transform-origin:bottom center;animation:bob 3.2s ease-in-out infinite}
.occ-eidFitr .b1{fill:#ff6f9a}.occ-eidFitr .b2{fill:#ffc23d;animation-delay:.5s}.occ-eidFitr .b3{fill:#3cc5b8;animation-delay:1s}
.occ-eidFitr .o-str{fill:none;stroke:#9a7b8a;stroke-width:1}.occ-eidFitr .o-shine{fill:#fff;opacity:.55}
.occ-eidFitr .o-moon{fill:#ffb703}.occ-eidFitr .o-st{fill:#ff6f9a}
.occ-eidAdha{background:linear-gradient(180deg,#cdeeff 0%,#e9f8ff 55%,#e3f5d3 100%);color:#0f4d55}
.occ-eidAdha .o-sun{fill:#ffd45c}.occ-eidAdha .o-grass{fill:#7bbf3f}.occ-eidAdha .o-moon{fill:#f0b429}
.occ-eidAdha .o-sheep{transform-box:fill-box;transform-origin:bottom center;animation:hop 1.6s cubic-bezier(.3,.6,.4,1) infinite}
.occ-eidAdha .o-wool circle{fill:#fff;stroke:#dfe7ea;stroke-width:1}.occ-eidAdha .o-head,.occ-eidAdha .o-leg{fill:#5b4a48}
.occ-eidAdha .o-eye{fill:#fff}.occ-eidAdha .o-pupil{fill:#222}.occ-eidAdha .o-bow{fill:#ff5d8f}
.occ-newyear{background:linear-gradient(110deg,#0c3b44,#11515b 50%,#1c6a4c)}
.occ-newyear .o-tree{fill:#5fbf5a}.occ-newyear .o-trunk{fill:#8a5a3b}
.occ-newyear .o-star2{fill:#ffd45c;transform-box:fill-box;transform-origin:center;animation:spin 6s linear infinite}
.occ-newyear .o-orn circle{animation:twinkle 1.6s ease-in-out infinite}.occ-newyear .o-orn circle:nth-child(2n){animation-delay:.6s}
.occ-newyear .o-rib{fill:#fff}.occ-newyear .o-ribl{fill:none;stroke:#fff;stroke-width:2}
.occ-newyear .o-gift{transform-box:fill-box;transform-origin:bottom center;animation:jiggle 2.8s ease-in-out infinite}.occ-newyear .g2{animation-delay:.8s}
.occ-newyear .o-snow{fill:#fff}.occ-newyear .o-pupil{fill:#1f2a30}.occ-newyear .o-carrot{fill:#ff8a3d}.occ-newyear .o-hat{fill:#1f2a30}
.occ-newyear .o-snowman{transform-box:fill-box;transform-origin:bottom center;animation:wobble 3.4s ease-in-out infinite}
.occ-fall{position:fixed;inset:0;pointer-events:none;z-index:15;overflow:hidden}
.occ-fall i{position:absolute;font-style:normal}
.occ-fall .pf{top:-30px;color:#ffd45c;animation:fall linear forwards}
.occ-fall .pc{top:-20px;width:8px;height:12px;border-radius:2px;animation:confetti linear forwards}
.occ-fall .pu{bottom:-30px;animation:rise ease-in forwards}
.occ-fall .c0{background:#ff6f9a;color:#ff6f9a}.occ-fall .c1{background:#ffc23d;color:#ffb703}.occ-fall .c2{background:#3cc5b8;color:#ff8fb1}.occ-fall .c3{background:#9b8cff}
.occ-fall .pu.c0,.occ-fall .pu.c1,.occ-fall .pu.c2{background:none}
.logo-acc{position:absolute;display:block;pointer-events:none;animation:accin .5s cubic-bezier(.3,1.4,.5,1) both}
.logo-acc svg{display:block;width:100%;height:auto;overflow:visible}
.acc-newyear{width:26px;inset-inline-start:-8px;top:-10px;transform:rotate(-20deg)}
.acc-ramadan,.acc-eidFitr{width:14px;inset-inline-start:-6px;top:-4px}
.acc-eidAdha{width:30px;inset-inline-start:-10px;bottom:-4px}
@keyframes accin{from{opacity:0;scale:.4}}
@keyframes bandin{from{opacity:0;transform:translateY(-12px)}}
@keyframes swing{0%,100%{transform:rotate(-7deg)}50%{transform:rotate(7deg)}}
@keyframes glow{0%,100%{opacity:.7}50%{opacity:1}}
@keyframes twinkle{0%,100%{opacity:.45}50%{opacity:1}}
@keyframes bob{0%,100%{transform:translateY(0) rotate(-3deg)}50%{transform:translateY(-6px) rotate(3deg)}}
@keyframes hop{0%,55%,100%{transform:translateY(0)}25%{transform:translateY(-9px)}}
@keyframes spin{to{transform:rotate(360deg)}}
@keyframes jiggle{0%,80%,100%{transform:rotate(0)}85%{transform:rotate(-6deg)}90%{transform:rotate(6deg)}95%{transform:rotate(-3deg)}}
@keyframes wobble{0%,100%{transform:rotate(-2deg)}50%{transform:rotate(2deg)}}
@keyframes fall{to{transform:translateY(110vh) rotate(200deg);opacity:0}}
@keyframes confetti{to{transform:translateY(110vh) rotate(540deg) translateX(30px);opacity:.2}}
@keyframes rise{to{transform:translateY(-115vh) translateX(20px);opacity:0}}
.snow-cv{position:fixed;inset:0;width:100%;height:100%;pointer-events:none;z-index:15}
.snow-btn{position:fixed;bottom:18px;inset-inline-start:16px;z-index:30;width:44px;height:44px;border-radius:50%;border:1px solid var(--line);background:rgba(255,255,255,.95);box-shadow:var(--sh);display:grid;place-items:center;cursor:pointer;padding:0}
.snow-btn svg{width:22px;height:22px;fill:none;stroke:#5aa3c8;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}
.snow-btn.is-off svg{stroke:#9fb3ba}.snow-btn.is-off svg .sl{stroke:#c0392b}
.sman{position:absolute;top:14px;inset-inline-end:16px;width:58px;height:76px;pointer-events:none;z-index:3;animation:smIn .7s cubic-bezier(.2,1.4,.4,1) .4s both}.sman svg{width:100%;height:100%;display:block;overflow:visible;filter:drop-shadow(0 3px 4px rgba(15,47,69,.18))}.sman .sm-snow{fill:#fff;stroke:#cfe3ea;stroke-width:1.2}.sman .sm-dot{fill:#1f2d3a}.sman .sm-nose{fill:#f08a24}.sman .sm-smile{fill:none;stroke:#1f2d3a;stroke-width:1.4;stroke-linecap:round}.sman .sm-scarf{fill:#d62f3f}.sman .sm-hat{fill:#1f2d3a}.sman .sm-band{fill:#d62f3f}.sman .sm-stick{fill:none;stroke:#7a4b2a;stroke-width:2.2;stroke-linecap:round}.sman svg>*:not(.sm-arm){transform-box:view-box}.sman svg{transform-origin:50% 100%;animation:smSway 4s ease-in-out 1.2s infinite}.sman .sm-wave{transform-box:view-box;transform-origin:15px 50px;animation:smWave 2.6s ease-in-out 1.4s infinite}@keyframes smIn{from{opacity:0;transform:translateY(14px) scale(.7)}to{opacity:1;transform:none}}@keyframes smSway{0%,100%{transform:rotate(-2deg)}50%{transform:rotate(2deg)}}@keyframes smWave{0%,60%,100%{transform:rotate(0)}15%,45%{transform:rotate(-16deg)}30%{transform:rotate(6deg)}}.card:has(.sman)>h2,.card:has(.sman)>.lead{padding-inline-end:66px}
@media(max-width:600px){.sman{width:50px;height:66px;top:12px;inset-inline-end:12px}}@media(prefers-reduced-motion:reduce){.sman,.sman svg,.sman .sm-wave{animation:none}}
@media(max-width:600px){.offer{font-size:12.5px}.offer-in{padding:.4rem 2.4rem}.occ-art svg{width:78px;height:32px}.occ-txt b{font-size:14px}.occ-txt small{font-size:11.5px}}
@media (prefers-reduced-motion: reduce){.offer,.offer *,.offer::after,.occ-band,.occ-band *,.logo-acc,.logo-acc *{animation:none!important}.offer::after{display:none}.occ-fall,.snow-cv,.snow-btn{display:none!important}}
@media print{.offer,header.site,.occ-band,.occ-fall,.snow-cv,.snow-btn,footer.site{display:none!important}}

/* اللوجو بيطلع بحركة زي الموقع: بيكبر من تحت زي الشتلة، واسم العيادة بعده */
.brandb.grow #logo{animation:lgrow .9s .1s cubic-bezier(.2,.8,.2,1) both}
.brandb.grow .cnb{animation:lslide .6s .55s cubic-bezier(.2,.7,.2,1) both}
@keyframes lgrow{from{clip-path:inset(100% 0 0 0);transform:translateY(8px) scale(.94);opacity:.2}to{clip-path:inset(0 0 0 0);transform:none;opacity:1}}
@keyframes lslide{from{opacity:0;transform:translateX(12px)}}
[dir=ltr] .brandb.grow .cnb{animation-name:lslide-l}@keyframes lslide-l{from{opacity:0;transform:translateX(-12px)}}
/* المواعيد والتليفونات: هادية ومرتبة زي جدول المواعيد في الموقع */
#ad h2{font-size:1.15rem}
#hrs li{border:0!important;border-bottom:1px solid var(--line)!important;border-radius:0!important;background:none!important;padding:.55rem 0!important;margin:0!important}
#acts{display:flex!important;flex-wrap:wrap;gap:.6rem;margin-top:12px}
#acts a{flex:1 1 160px;flex-direction:row!important;align-items:center;justify-content:center;gap:.5rem;border:1.5px solid var(--teal)!important;border-radius:999px!important;padding:.55rem 1rem!important;color:var(--teal)!important;font:700 15px "Cairo",sans-serif;min-height:46px;background:transparent}
#acts a small{font-size:13px!important;color:inherit!important;font-weight:600}
#acts a b{font-weight:800}
#acts .wa{flex-basis:100%;background:#1fae54!important;border-color:#1fae54!important;color:#fff!important}
#addr{margin:12px 0 0;color:var(--muted);font-size:.92rem}
#addr a{font-weight:700;margin-inline-start:.3rem}
.snow-btn{color:#5aa3c8}
@media (prefers-color-scheme: dark){#acts a{border-color:var(--lk)!important;color:var(--lk)!important}#acts .wa{color:#fff!important}.snow-btn svg{stroke:#9fd4ec}}
@media (prefers-reduced-motion: reduce){.brandb.grow #logo,.brandb.grow .cnb{animation:none!important}}

/* الموبايل: هادي ومرتب، والفورم أول حاجة (صاحب العيادة: «الدنيا زحمة أوي») */
.bs,.docm,.flinks{display:none}
.flang{max-width:1180px;margin:.8rem auto 0;text-align:start}
.langlnk{background:none;border:1px solid rgba(255,255,255,.3);border-radius:99px;color:#fff;font:700 13px "Cairo",sans-serif;padding:.25rem .9rem;min-height:34px;cursor:pointer}
@media(max-width:700px){
  .hwrap{padding:.45rem 16px;gap:.5rem}
  header.site #logo{height:38px;max-width:140px;padding:2px 4px}
  .brandb.haslogo .cnb{display:none}
  .bl{display:none}.bs{display:inline}
  .back{min-height:34px;padding:.15rem .85rem;font-size:13px}
  .docm{display:block;margin:0;padding:0 16px .45rem;font:700 13px/1.4 "Cairo",sans-serif;color:var(--green-d);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  .docm[hidden]{display:none}
  nav.links{display:none!important}
  .flinks{display:flex;flex-wrap:wrap;gap:.35rem 1rem;max-width:1180px;margin:1rem auto 0;font:600 14px "Cairo",sans-serif}
  .flinks[hidden]{display:none}
  .offer{display:none!important}
  .occ-band .ow{padding:.3rem 12px;gap:.5rem}
  .occ-art svg{width:58px;height:24px}
  .occ-txt b{font-size:13px;line-height:1.35;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
  .occ-txt small{display:none}
  .occ-x{min-width:28px;min-height:28px;font-size:16px}
  .card,#view{margin-top:14px}
  .snow-btn{width:36px;height:36px;bottom:12px;inset-inline-start:12px}
  .snow-btn svg{width:18px;height:18px}
  .logo-acc{display:none}
}
@media (prefers-color-scheme: dark){.docm{color:#a6d977}}

/* الرأس: اللوجو كبير في النص، واسم الدكتور تحته، واللينكات تحتهم (صاحب العيادة، ٢٩ ديسمبر) */
.hwrap{justify-content:center;padding:.8rem 4% .35rem}
.brandb{flex:none;flex-direction:column;gap:.25rem;text-align:center}
header.site #logo{height:64px;max-width:230px;background:none;padding:0;border-radius:0}
.brandb.haslogo .cnb #cn,.brandb.haslogo .cnb #tag{display:none}
.brandb:not(.haslogo) .cnb{align-items:center}
#docn{font-size:.95rem}
nav.links{justify-content:center;padding-bottom:.6rem}
@media(max-width:700px){
  .hwrap{padding:.6rem 16px .2rem}
  header.site #logo{height:52px;max-width:190px}
  .brandb.haslogo .cnb{display:flex}
  .docm{display:none!important}
}
/* الوضع الليلي: بيمشي مع إعداد الموبايل أو الكمبيوتر لوحده، زي الموقع */
@media (prefers-color-scheme: dark){
  :root{color-scheme:dark;--bg:#0d1b1f;--soft:#11242a;--mint:#14302c;--line:#24423f;--ink:#e3eeec;--muted:#a3b9bb;--card:#132a2f;--hd:#93d8cc;--lk:#7fd0db;--brand:#13808b;--sh:0 10px 30px rgba(0,0,0,.35)}
  header.site{background:rgba(13,27,31,.92)}
  #docn{color:#a6d977}
  .snow-btn{background:rgba(19,42,47,.95)}
  .btn{background:#13808b}
  .btn.bio,.btn.alt,.btn.ghost{background:transparent;color:var(--lk);border-color:var(--lk)}
  .back{background:#13808b}
  footer.site{background:#08262b}
  select,input,textarea{background:#0f2226;border-color:#2c4a4b;color:var(--ink)}
  select:focus,input:focus{outline-color:#1f4d52}
  .card,.bar,.appbar,.stat,.sec,.doc,details.kid>summary,.fold,.fbw>summary,.opw>summary,.upw>summary,.kt,.kspec,.ptnx,.ptleft,.ptsoon,.ptw>summary .ic,.fold>summary .ic,.fbw>summary .ic,.opw>summary .ic,.uprow,.qaitem,.vxcard{background:var(--card)!important;color:var(--ink);border-color:var(--line)}
  .kt[aria-selected=true]{background:#13808b!important;color:#fff}
  .qaa{background:#16302a}.qawarn,.sec.warn,.sec.late{background:#3a2a14!important;color:#f5c27a}
  .paybox{background:#102a33;border-color:#2c6d80}
  #ann,.br,.kb1,.ks.lt,.ptbar,.pthow ul.ptsum,.ptrw li.can{background:var(--soft)!important;color:var(--ink)}
  .sec td,.chart .gl{border-color:var(--line);stroke:#24423f}
  .chart .ax{fill:#a3b9bb}
  .msg.err{color:#ff8a80}
  #hints .hn b,.bar .meta b{color:var(--ink)}
}
</style></head><body>
<div id="offer" class="offer" hidden></div>
<header class="site"><div class="hwrap">
  <a class="brandb" id="brandb"><img id="logo" alt="" hidden><span class="cnb"><h1 id="cn"></h1><p id="docn" hidden></p><p id="tag"></p></span></a>
</div><p class="docm" id="docm" hidden></p><nav class="links" id="links" hidden></nav></header>
<div id="occ"></div>
<main>
<section id="ask">
 <div class="card">
  <h2 id="title"></h2>
  <p class="lead" id="lead"></p>
  <div id="dobw"><label for="d" data-t="dob"></label>
  <div class="row"><select id="d"><option value=""></option></select><select id="mo"><option value=""></option></select><select id="y"><option value=""></option></select></div></div>
  <div id="phw" hidden><label for="p4" data-t="p4"></label><input id="p4" inputmode="numeric" autocomplete="off" maxlength="4" placeholder="----"><div id="hints" hidden></div></div>
  <div id="wcw" hidden><label for="wc" data-t="wa_code"></label><input id="wc" inputmode="numeric" autocomplete="one-time-code" maxlength="6" placeholder="------"></div>
  <div id="cdw" hidden><label for="cd" data-t="code"></label><input id="cd" inputmode="numeric" autocomplete="one-time-code" maxlength="6" placeholder="------"></div>
  <button class="btn bio" id="bio" type="button" hidden data-t="bio_open"></button>
  <label class="rem"><input type="checkbox" id="remember"><span data-t="remember"></span></label>
  <button class="btn" id="go" type="button" data-t="go"></button>
  <div class="msg" id="msg" role="status"></div>
 </div>
 <p class="safe" data-t="safe"></p>
</section>
<section id="home" hidden><div class="card"><p data-t="home"></p></div></section>
<section id="view" hidden></section>
<section id="adbox" hidden aria-label="إعلانات"></section>
<section id="ad" hidden><h2 data-t="hours"></h2><div id="ann" hidden></div><ul id="hrs"></ul><div id="acts"></div><p id="addr"></p></section>
</main>
<footer class="site"><div class="fgrid"><div><p class="fname" id="fname"></p><p id="fdoc"></p><p id="faddr"></p></div><div id="fph"></div></div>
<nav class="flinks" id="flinks" hidden></nav>
<div class="copy"><div data-t="credit1" dir="auto"></div><div data-t="credit2" dir="auto"></div></div></footer>
<script>
// wrangler bundles with esbuild's keepNames, which puts __name(fn, "fn") calls
// inside these functions. The page has no __name of its own, so without this
// line the script stops at its first line and every label stays empty.
var __name = function (fn) { return fn }
${ppDerive.toString()}
${ppDecrypt.toString()}
(${viewerMain.toString()})()
</script></body></html>
`
