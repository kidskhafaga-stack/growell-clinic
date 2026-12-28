# موقع العيادة — الجزء اللي على Cloudflare

ده الـ Worker اللي بيقف بين **PediaPro** (جوه العيادة) وموقع العيادة — أي
عيادة عندها موقع وفتحت «موقع العيادة» من «الموديولات» (أولها growellclinic.com).
كل عيادة ترفع Worker بتاعها بحسابها على Cloudflare. خطة الشغل كلها في
`WEBSITE_PLAN.md`.

* PediaPro هو اللي بيكلّمه: يبعت المحتوى («انشر على الموقع») ويسحب طلبات الحجز.
* الموقع بيقرا المحتوى من `/api/site`، والأهل بيبعتوا طلب الحجز على `/api/booking`.
* مفيش حاجة هنا تقدر توصل لـ PediaPro، ومفيش أي بيان من ملف طفل بيوصل هنا.

## الرفع (صاحب العيادة بنفسه — بعد الموافقة بس)

```
copy wrangler.toml.template wrangler.toml
npx wrangler login
npx wrangler kv namespace create SITE
```

حط الـ id اللي ظهر في `wrangler.toml`، وبعدين:

```
npx wrangler secret put SITE_SYNC_KEY
npx wrangler deploy
```

`secret put` بيطلب المفتاح من الكيبورد — **ما يتكتبش في أي ملف.** وبعدين في
`clinic.env` على جهاز العيادة:

```
SITE_URL=https://<عنوان الـ Worker>
SITE_SYNC_KEY=<نفس المفتاح>
```

## على صفحات الموقع

الـ Worker نفسه بيقدّم `site.js` على `/site.js`، فالصفحة بتحمّله من عنوانه مرة واحدة،
وأي نسخة جديدة بعد كده بتيجي مع رفع الـ Worker، من غير ما حد ينسخ ملف على الموقع تاني.
لما الـ Worker يترفع بعد تعديل `site.js`، شغّل الأول `node build-rate.mjs` علشان
`site_js.js` يتعمل من جديد (الاختبارات بتفشل لو نسيته).

```html
<script src="https://<عنوان الـ Worker>/site.js" defer></script>
<div data-pp="services"></div>
<div data-pp="reviews"></div>
<form data-pp-booking>
  <input name="name" required> <input name="phone" required>
  <input name="wanted_date" type="date"> <textarea name="message"></textarea>
  <input name="website" style="display:none" tabindex="-1" autocomplete="off">
  <button>اطلب موعد</button>
</form>
```

الأماكن: `services` · `articles` · `videos` · `photos` · `reviews` · `about` · `hours`.

بعد ما الطلب يوصل، لو العيادة مختارة «بعربون أونلاين» والدفع أونلاين شغال، الفورم نفسه
بيعرض تحت «طلبك وصل» مبلغ العربون وإنستاباي أو المحفظة بزرار «انسخ»، ويقول للأهل يكتبوا
رقم تليفونهم في ملاحظة التحويل (ي-٥). البيانات دي بتيجي مع المحتوى من «انشر على الموقع»،
والشكل بالـ classes: `pp-deposit` · `pp-dep-line` · `pp-dep-copy` · `pp-dep-note`.

## التقييم بعد الزيارة على الموقع (م-٩)

نفس الـ Worker بيقدّم كمان **سياسة خصوصية العيادة** على `‎/privacy‎` (و`‎/privacy?lang=en‎`)،
باسم العيادة وعنوانها وتليفونها من آخر نشر — ده العنوان اللي بيتكتب في Meta
(«Privacy policy URL»، و`‎/privacy#delete‎` في «User data deletion»).

نفس الـ Worker بيقدّم صفحة التقييم على `‎/rate/‎` — نفس الصفحة اللي في
`outside/survey` بالظبط، من غير Vercel ولا Supabase. في البرنامج: الرسائل ←
الاستبيان ← «صفحة التقييم على موقع العيادة» (بتظهر بس لما «إدارة موقعك» تكون
مفتوحة، والسطرين `SITE_URL` و`SITE_SYNC_KEY` في `clinic.env`).

* لو الـ Worker على عنوان `workers.dev`، اللينك بيبقى عليه.
* لو عايزه يبقى جزء من موقعك نفسه (`your-clinic.com/rate/`): في Cloudflare
  حط للـ Worker «Route» على `your-clinic.com/rate*` و`your-clinic.com/api/*`،
  واكتب `SITE_URL=https://your-clinic.com`.
* اللي بيطلع: اسم المؤسسة واللوجو واسم القسم والأسئلة بس. الردود بتتسحب
  للبرنامج وبتتمسح من هنا، والاستبيان اللي محدش جاوبه بيخلص بعد 30 يوم.

لو اتغيّر `outside/survey/index.html` أو `survey.js`:

```
node build-rate.mjs
```

## الاختبار

```
node test/worker.test.mjs
node test/survey.test.mjs
```
