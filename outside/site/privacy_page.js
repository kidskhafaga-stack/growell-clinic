// The clinic's privacy policy (WEBSITE_PLAN.md م-٢٥), served by the site's
// Worker at /privacy — Arabic by default, English with ?lang=en.
//
// Meta asks for a privacy policy address before it reviews the app that
// carries the clinic's WhatsApp, Messenger and Instagram messages, and a
// family has the right to read what happens to what they send. The words
// describe what the program and its Workers actually do; the clinic's name,
// address and phone come from what the clinic last published («انشر على
// الموقع»), so the same page serves any clinic and is never out of date.
// «#delete» is the part Meta's «User data deletion» field points to.

const UPDATED = '2026-12-28';

function esc(v) {
  return String(v == null ? '' : v).replace(/[&<>"']/g, (c) => (
    { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

const WORDS = {
  ar: {
    dir: 'rtl', title: 'سياسة الخصوصية', clinicless: 'العيادة', updated: 'آخر تحديث',
    other: 'English', otherHref: '?lang=en',
    sections: (c) => [
      ['مين إحنا', `<p>الصفحة دي بتشرح إزاي ${c.name} بتتعامل مع البيانات اللي بتوصلنا من الموقع، ومن رسايل واتساب وماسنجر وإنستجرام، ومن صفحة الأهل والاستبيان بعد الزيارة.</p>${c.contact}`],
      ['إيه اللي بيوصلنا', `<ul>
        <li><b>طلب الحجز من الموقع:</b> الاسم ورقم الموبايل والميعاد اللي تحبوه والرسالة اللي بتكتبوها.</li>
        <li><b>الرسايل:</b> اللي بتبعتوه لنا على واتساب أو ماسنجر أو إنستجرام، واسم الحساب ورقمه زي ما Meta بتبعته.</li>
        <li><b>الاستبيان بعد الزيارة:</b> التقييم والتعليق اللي بتكتبوه، وبنسأل قبل ما ننشر أي تعليق.</li>
        <li><b>صفحة الأهل:</b> ملخص زيارات الطفل وتطعيماته اللي العيادة بتبعته لكم بنفسها.</li>
      </ul><p>مش بنجمع بيانات عشان الإعلانات.</p>`],
      ['بنستخدمها في إيه', `<p>عشان نرد عليكم ونأكد المواعيد، ونفكّركم بالتطعيمات والمتابعة، ونحسّن الخدمة. المساعد الذكي في البرنامج ممكن يقترح رد، لكن واحد من فريق العيادة هو اللي بيراجع ويبعت.</p>`],
      ['بتتحفظ فين ولحد إمتى', `<ul>
        <li>ملف الطفل ومواعيده محفوظين على جهاز العيادة نفسها، مش على الإنترنت.</li>
        <li>طلبات الحجز وإجابات الاستبيان والرسايل بتستنى على Cloudflare لحد ما برنامج العيادة ياخدها، وبعدها بتتمسح من هناك. ولو ما اتاخدتش: الرسايل بتتمسح بعد ٧ أيام، وطلبات الحجز بعد ٣٠ يوم، والاستبيان بعد ٦٠ يوم على الأكثر.</li>
        <li>صفحة الأهل متشفّرة، وما بتتفتحش غير بتاريخ ميلاد الطفل وآخر ٤ أرقام من الموبايل، وبتتمسح لوحدها لما مدتها تخلص.</li>
      </ul>`],
      ['مين تاني بيشوفها', `<p>ما بنبيعش بياناتكم ولا بنديها لحد عشان الإعلانات. الرسايل بتعدّي على Meta (واتساب وماسنجر وإنستجرام) لأنها هي اللي بتوصّلها، والصفحات دي شغالة على Cloudflare. الاتنين بيشتغلوا لحسابنا عشان يوصّلوا الخدمة بس.</p>`],
      ['حقكم في بياناتكم', `<p id="delete">من حقكم تطلبوا نسخة من بياناتكم، أو تصحيحها، أو مسحها، أو إننا نبطّل نبعت لكم رسايل. كلمونا أو ابعتوا لنا على واتساب بالرقم اللي تحت، وهننفّذ الطلب خلال ٣٠ يوم. السجل الطبي اللي العيادة لازم تحتفظ بيه لرعاية الطفل بيفضل محفوظ عندنا، وهنقولكم ده بوضوح.</p>${c.contact}`],
    ],
    contactLines: (c) => [c.address && `العنوان: ${c.address}`, c.phone && `التليفون وواتساب: <a href="tel:${c.tel}" dir="ltr">${c.phone}</a>`],
  },
  en: {
    dir: 'ltr', title: 'Privacy policy', clinicless: 'The clinic', updated: 'Last updated',
    other: 'العربية', otherHref: '?lang=ar',
    sections: (c) => [
      ['Who we are', `<p>This page explains how ${c.name} handles what reaches us from our website, from WhatsApp, Messenger and Instagram messages, and from the parents' page and the survey after a visit.</p>${c.contact}`],
      ['What reaches us', `<ul>
        <li><b>A booking request on the website:</b> the name, mobile number, preferred time and the message you type.</li>
        <li><b>Messages:</b> what you send us on WhatsApp, Messenger or Instagram, and the account name and number Meta passes on with them.</li>
        <li><b>The survey after a visit:</b> the rating and comment you write; we ask before publishing any comment.</li>
        <li><b>The parents' page:</b> the summary of your child's visits and vaccines that the clinic itself sends you.</li>
      </ul><p>We collect nothing for advertising.</p>`],
      ['What we use it for', `<p>To answer you and confirm appointments, to remind you of vaccines and follow-ups, and to improve our service. The assistant in our program may suggest a reply, but a member of the clinic's staff reviews and sends it.</p>`],
      ['Where it is kept and for how long', `<ul>
        <li>Your child's file and appointments are kept on the clinic's own computer, not on the internet.</li>
        <li>Booking requests, survey answers and messages wait on Cloudflare only until the clinic's program collects them, and are then deleted there. If they are not collected, messages are deleted after 7 days, booking requests after 30 days, and survey answers after at most 60 days.</li>
        <li>The parents' page is encrypted, opens only with the child's date of birth and the last 4 digits of the mobile number, and deletes itself when it expires.</li>
      </ul>`],
      ['Who else sees it', `<p>We do not sell your data or share it for advertising. Messages pass through Meta (WhatsApp, Messenger and Instagram), which delivers them, and these pages run on Cloudflare; both act for us only to deliver the service.</p>`],
      ['Your rights over your data', `<p id="delete">You may ask for a copy of your data, for it to be corrected or deleted, or for us to stop sending you messages. Call us or message us on WhatsApp at the number below and we will carry it out within 30 days. The medical record the clinic must keep for your child's care stays with us, and we will tell you so plainly.</p>${c.contact}`],
    ],
    contactLines: (c) => [c.address && `Address: ${c.address}`, c.phone && `Phone and WhatsApp: <a href="tel:${c.tel}">${c.phone}</a>`],
  },
};

// The program's own line, word for word (app/__init__.py «copyright_notice»):
// the login page, the printouts and now the clinic's pages say the same.
const COPYRIGHT = '© 2026 Eng. Mohamed Khafaga · جميع الحقوق محفوظة · محمي بموجب القانون المصري رقم 82 لسنة 2002.';
const LOGO = /^data:image\/(png|jpeg|webp);base64,[A-Za-z0-9+/=]+$/;
const COLOUR = /^#[0-9a-fA-F]{6}$/;
const GREEN = '#7bbf3f';   // the identity's second colour (هوية GROWELL)

// site: what the clinic published (or null); lang: 'ar' | 'en'.
// The page wears the clinic's identity: its logo, its colour and corners
// from «شكل الموقع», on the site's own fonts — the same clinic as its site.
export function privacyPage(site, lang) {
  const w = WORDS[lang === 'en' ? 'en' : 'ar'];
  const clinic = (site && site.clinic) || {};
  const look = (site && site.look) || {};
  const pick = (k) => String(clinic[`${k}_${lang === 'en' ? 'en' : 'ar'}`] || clinic[`${k}_ar`] || clinic[`${k}_en`] || '').trim();
  const phone = String(clinic.phone || '').trim();
  const c = {
    name: esc(pick('name') || w.clinicless),
    address: esc(pick('address')),
    phone: esc(phone),
    tel: esc(phone.replace(/[^0-9+]/g, '')),
  };
  const colour = COLOUR.test(look.colour || '') ? look.colour : '#0f5c66';
  const radius = look.corners === 'square' ? '6px' : '18px';
  const logo = typeof site?.logo === 'string' && site.logo.length < 2_000_000 && LOGO.test(site.logo)
    ? `<img class="logo" src="${site.logo}" alt="${c.name}">` : '';
  // The clinic's banner («صورة الغلاف»: its logo, its doctor, its words — the
  // one on its Google and YouTube pages), when it published one. It already
  // carries the logo, so the logo is not shown a second time under it.
  const banner = typeof site?.banner === 'string' && site.banner.length < 3_000_000 && LOGO.test(site.banner)
    ? `<img class="banner" src="${site.banner}" alt="${c.name}">` : '';
  const lines = w.contactLines(c).filter(Boolean);
  c.contact = lines.length ? `<p class="contact">${lines.join('<br>')}</p>` : '';
  const body = w.sections(c).map(([h, html]) => `<section><h2>${h}</h2>${html}</section>`).join('\n');
  return `<!DOCTYPE html>
<html lang="${lang === 'en' ? 'en' : 'ar'}" dir="${w.dir}"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="theme-color" content="${colour}">
<title>${w.title} — ${c.name}</title>
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Cairo:wght@600;700;800&family=Tajawal:wght@400;500;700&display=swap" rel="stylesheet">
<style>
:root{--c:${colour};--g:${GREEN};--r:${radius}}
*{box-sizing:border-box}
body{margin:0;font-family:Tajawal,Cairo,system-ui,-apple-system,"Segoe UI",sans-serif;color:#26403c;background:#f5f8f7;
  font-size:1.06rem;line-height:1.95}
header{background:#fff;text-align:center;padding:30px 20px 26px;position:relative;box-shadow:0 1px 0 rgba(0,0,0,.05)}
header.has-banner{padding:0 0 16px;display:flex;flex-direction:column;align-items:center;
  background:color-mix(in srgb,var(--g) 8%,#fff)}
.banner{display:block;width:100%;max-width:1200px;margin:0 auto 10px;height:auto}
header.has-banner .lang{position:static;order:3;margin-top:10px;background:#fff}
header::after{content:"";position:absolute;inset-inline:0;bottom:0;height:5px;background:linear-gradient(90deg,var(--c),var(--g))}
.lang{position:absolute;top:16px;inset-inline-end:18px;color:var(--c);font-weight:700;text-decoration:none;font-size:.92rem;
  border:1.5px solid color-mix(in srgb,var(--c) 35%,#fff);padding:3px 16px;border-radius:999px}
.lang:hover{background:color-mix(in srgb,var(--c) 8%,#fff)}
.logo{display:block;margin:0 auto 12px;max-height:120px;max-width:min(320px,80%);height:auto}
h1{font-family:Cairo,Tajawal,sans-serif;font-size:1.65rem;margin:0;color:var(--c);font-weight:800}
.sub{margin:2px 0 0;color:#6b7d79;font-size:1rem}
main{max-width:740px;margin:26px auto 0;padding:0 16px 20px}
section{background:#fff;border-radius:var(--r);padding:8px 26px 16px;margin:0 0 16px;box-shadow:0 2px 12px rgba(20,60,60,.06);
  animation:up .45s ease both}
section:nth-child(2){animation-delay:.04s}section:nth-child(3){animation-delay:.08s}section:nth-child(4){animation-delay:.12s}
section:nth-child(5){animation-delay:.16s}section:nth-child(6){animation-delay:.2s}
@keyframes up{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}
@media (prefers-reduced-motion:reduce){section{animation:none}}
h2{font-family:Cairo,Tajawal,sans-serif;font-size:1.2rem;margin:16px 0 8px;color:var(--c);font-weight:700;
  padding-inline-start:14px;border-inline-start:4px solid var(--g);line-height:1.5}
p{margin:6px 0 10px}
ul{padding-inline-start:22px;margin:6px 0 10px}li{margin:6px 0}li::marker{color:var(--g)}
b{color:#1d3532}
a{color:var(--c);font-weight:700}
.contact{background:color-mix(in srgb,var(--c) 6%,#fff);border-radius:calc(var(--r) - 6px);padding:12px 16px;margin-top:12px}
footer{text-align:center;color:#71817d;font-size:.86rem;padding:8px 16px 34px}
footer .made{display:block;margin-top:6px;font-size:.78rem;opacity:.85}
@media (max-width:520px){body{font-size:1rem}section{padding:6px 18px 12px}h1{font-size:1.4rem}.logo{max-height:96px}}
</style></head><body>
<header${banner ? ' class="has-banner"' : ''}><a class="lang" href="${w.otherHref}">${w.other}</a>${banner || logo}<h1>${w.title}</h1>${banner ? '' : `<p class="sub">${c.name}</p>`}</header>
<main>
${body}
</main>
<footer>${w.updated}: ${UPDATED}<span class="made" dir="ltr">PediaPro · ${COPYRIGHT}</span></footer>
</body></html>`;
}
