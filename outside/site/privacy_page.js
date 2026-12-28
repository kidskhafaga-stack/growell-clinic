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

// site: what the clinic published (or null); lang: 'ar' | 'en'.
export function privacyPage(site, lang) {
  const w = WORDS[lang === 'en' ? 'en' : 'ar'];
  const clinic = (site && site.clinic) || {};
  const pick = (k) => String(clinic[`${k}_${lang === 'en' ? 'en' : 'ar'}`] || clinic[`${k}_ar`] || clinic[`${k}_en`] || '').trim();
  const phone = String(clinic.phone || '').trim();
  const c = {
    name: esc(pick('name') || w.clinicless),
    address: esc(pick('address')),
    phone: esc(phone),
    tel: esc(phone.replace(/[^0-9+]/g, '')),
  };
  const lines = w.contactLines(c).filter(Boolean);
  c.contact = lines.length ? `<p class="contact">${lines.join('<br>')}</p>` : '';
  const body = w.sections(c).map(([h, html]) => `<section><h2>${h}</h2>${html}</section>`).join('\n');
  return `<!DOCTYPE html>
<html lang="${lang === 'en' ? 'en' : 'ar'}" dir="${w.dir}"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>${w.title} — ${c.name}</title>
<style>
body{margin:0;font-family:Tajawal,Cairo,system-ui,-apple-system,"Segoe UI",sans-serif;color:#1f2d2b;background:#f6f8f7;line-height:1.75}
main{max-width:760px;margin:0 auto;padding:28px 20px 48px}
header{display:flex;justify-content:space-between;align-items:baseline;gap:12px;flex-wrap:wrap;border-bottom:3px solid #2e8b57;margin-bottom:18px}
h1{font-size:1.6rem;margin:0 0 8px;color:#1b5e3b}h2{font-size:1.15rem;margin:22px 0 6px;color:#1b5e3b}
section{background:#fff;border-radius:12px;padding:4px 18px 10px;margin:12px 0;box-shadow:0 1px 3px rgba(0,0,0,.06)}
ul{padding-inline-start:20px}a{color:#1b6fa8}.contact{background:#eef6f1;border-radius:8px;padding:8px 12px}
.muted{color:#5f6f6b;font-size:.9rem}
</style></head><body><main>
<header><h1>${w.title} — ${c.name}</h1><a href="${w.otherHref}">${w.other}</a></header>
${body}
<p class="muted">${w.updated}: ${UPDATED}</p>
</main></body></html>`;
}
