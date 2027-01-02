"""The user guide, as data — so it can be filtered by what you are allowed to do.

The guide used to be 240 lines of Jinja with the Arabic and the English of every
bullet written twice, one ``{% if ar %}`` apart. It said the same thing to
everybody: signing in as an admin, a doctor and a receptionist and measuring the
rendered page gave 4,193 / 4,114 / 4,075 characters — a 3% spread, which is the
size of the person's name in the top bar. A receptionist read a section on the
doctor's statement of account and one on writing a prescription, and neither
screen exists for them.

Holding the sections here instead makes that fixable: every section names the
**module** it describes, and the route hands the user only the sections their
role can actually reach. It also makes it checkable — a test can assert that
reception is never told about the doctor's statement, which it cannot do while
the text lives inside a template.

``capability`` is the second gate, and it is not decoration: module access says
"you can open Finance", a capability says "you may take money" or "you may move
the clinic's own cash between tills". Two people with the same module see
different sections, which is exactly how the screens themselves behave.

Sections whose module is ``None`` are for everybody — signing in, your own
account, the language switch.
"""
from app.models.permissions import MODULES

# Each section: key, module gate (None = everyone), optional capability gate,
# icon, (ar, en) title, and the bullets as (ar, en) pairs.
#
# The bullets carry <b> markup and are rendered unescaped. They are written
# here, in this file, and nothing user-supplied reaches them.
SECTIONS = [
    {
        "key": "basics",
        "module": None,
        "icon": "box-arrow-in-right",
        "title": ("الدخول وحسابك", "Signing in & your account"),
        "lines": [
            ("سجّل الدخول باسم المستخدم وكلمة المرور. كل مستخدم له <b>دور</b> "
             "بيحدد الأقسام اللي بيشوفها والعمليات اللي يقدر يعملها.",
             "Sign in with your username and password. Each user has a "
             "<b>role</b> that decides which sections they see and what they "
             "may do."),
            ("<b>القايمة الجانبية:</b> فوقها خانة «دوّر على صفحة أو طفل» — اكتب "
             "اسم الصفحة أو اسم الطفل أو رقم ملفه أو تليفون الأهل، واختار بالأسهم "
             "وEnter، أو اضغط Ctrl+K من أي مكان. الصفحات اللي بتطلع هي اللي "
             "مسموحلك تفتحها بس، والمدير يقدر يقفل الخانة للعيادة كلها من "
             "الإعدادات ← «شعار العيادة». في المستشفى القايمة متقسمة أقسام (العيادة، "
             "المستشفى، الفلوس والمخزن، الجودة، التقارير والرسايل، الإدارة)، وكل "
             "قسم بيتقفل ويتفتح من عنوانه والاختيار بيفضل محفوظ على الجهاز ده؛ "
             "القسم اللي فيه الصفحة اللي انت فيها بيفضل مفتوح. وزرار [ بيصغّر "
             "القايمة لأيقونات. ومن «صفحتي» ← «تخصيص الواجهة» ← «شكل القايمة "
             "الجانبية» تقدر تختار «زجاجي»: القايمة بتبقى لوح زجاج عايم بألوان "
             "العيادة، وعدسة زجاج بتمشي ورا الماوس على الصفحات، وتحت صورتك. ده شكل بس وليك انت لوحدك — نفس الصفحات ونفس "
             "الصلاحيات، وكل واحد تاني بيفضل يشوف الشكل اللي يختاره.",
             "<b>The side menu:</b> at its top, «Find a page or a child» — type a "
             "page's name, a child's name, file number or a parent's phone, pick "
             "with the arrows and Enter, or press Ctrl+K from anywhere. Only pages "
             "you may open are offered; the administration can switch the box "
             "off for the whole clinic in Settings → «Clinic logo». In a hospital the menu is in sections "
             "(Clinic, Hospital, Money and stock, Quality, Reports and messages, "
             "Administration); each folds from its title and stays as you left it "
             "on this computer, and the section holding the page you are on stays "
             "open. The [ key shrinks the menu to icons. On «My page» → "
             "«Interface» → «Side menu look» you can choose «Glass»: a floating "
             "glass panel in the clinic's colours, a glass lens that follows the "
             "pointer down the pages, and your photo at the bottom. Looks only, and yours alone — the same pages and "
             "permissions, and everybody else keeps the look they chose."),
            ("من الشريط العلوي: تبديل اللغة (عربي/إنجليزي) والشكل: فاتح أو داكن أو "
             "زي الجهاز — الاختيار بيتحفظ لحسابك، وهو نفسه اللي في «صفحتي».",
             "From the top bar: switch language (Arabic/English) and the look: "
             "light, dark or same as the device — the choice is saved to your "
             "account, and it is the same one as on «My page»."),
            ("<b>حسابي</b>: تغيير كلمة المرور والصورة الشخصية. الأطباء كمان "
             "بيرفعوا التوقيع والختم اللي بيظهروا على الروشتة والتقارير.",
             "<b>My profile</b>: change your password and photo. Doctors also "
             "upload the signature and stamp used on prescriptions and "
             "reports."),
            ("كل عملية بتتسجّل باسمك ووقتها في سجل النشاط.",
             "Every action is recorded with your name and the time in the "
             "activity log."),
        ],
    },
    {
        "key": "dashboard",
        "module": "dashboard",
        "icon": "speedometer2",
        "title": ("لوحة اليوم", "Today's dashboard"),
        "lines": [
            ("أول شاشة بعد الدخول: مواعيد النهارده، المنتظرين، والتنبيهات اللي "
             "تخصّ دورك أنت.",
             "The first screen after signing in: today's appointments, who is "
             "waiting, and the alerts that belong to your role."),
            ("الأرقام بتتحدّث لحظياً من غير ما تعيد تحميل الصفحة.",
             "The figures refresh live — no page reload."),
        ],
    },
    {
        "key": "patients",
        "module": "patients",
        "icon": "people",
        "title": ("المرضى والملفات", "Patients & files"),
        "lines": [
            ("<b>مريض جديد</b> من المرضى ← «مريض جديد». الإخوة بيترابطوا تلقائياً "
             "تحت نفس اسم العائلة.",
             "<b>New patient</b> from Patients → \"New patient\". Siblings are "
             "linked automatically under the same family name."),
            ("<b>استمارات العيادة</b> (الإعدادات ← «منشئ الاستمارات»، لصاحب صلاحية "
             "«تصميم الاستمارات»): اعمل استمارة باسمها، وقول بتتملا فين (ملف الطفل، "
             "الكشف، أو الإقامة لو الأسرّة مفتوحة) ومين بيملاها (طبية أو "
             "الاستقبال)، وضيف خانات: عنوان قسم، نص، رقم بوحدة ومدى، تاريخ، نعم/لا، "
             "اختيار واحد أو متعدد — عربي وإنجليزي، وإجبارية ولا لأ، وبالترتيب. "
             "الاستمارة بتتملا من «الاستمارات» في ملف الطفل أو الكشف أو الإقامة، "
             "وبتتطبع A4، و«الأرقام» بتعدّ كل خانة بفترة وبتصدّر CSV. كود الخانة "
             "ونوعها ما بيتغيّروش، والخانة اللي اتملت بتتخبّى مش بتتمسح، وكل "
             "استمارة متملية بتفضل بشكلها وقت ما اتملت.",
             "<b>The clinic's forms</b> (Settings → «Form builder», for whoever "
             "holds «Design the clinic's forms»): make a form with its name, "
             "say where it is filled (the child's file, a visit, or a stay "
             "where the wards are on) and who fills it (clinical or the "
             "desk), and add fields: a section heading, text, a number with "
             "unit and range, a date, yes/no, one or several choices — Arabic "
             "and English, required or not, in order. It is filled from "
             "«Forms» on the child's file, the visit or the stay, prints on "
             "A4, and «Numbers» counts each field over a period and exports "
             "CSV. A field's code and kind never change, a field with answers "
             "is hidden rather than deleted, and each filled form keeps the "
             "shape it was filled on."),
            ("<b>ملف المريض</b>: البيانات، أولياء الأمور، الإخوة، التنبيهات "
             "الطبية، والتأمين/العضوية.",
             "<b>Patient file</b>: details, guardians, siblings, medical "
             "alerts, and insurance/membership."),
            ("<b>استيراد جماعي</b>: نزّل قالب Excel/CSV، املأه وارفعه — بتظهر "
             "معاينة بالصفوف الصالحة والأخطاء، ومفيش حاجة بتتحفظ قبل التأكيد.",
             "<b>Bulk import</b>: download the Excel/CSV template, fill it and "
             "upload — a preview shows valid rows and errors, and nothing is "
             "saved until you confirm."),
            ("<b>استيراد التاريخ السابق</b> (زيارات وفلوس قديمة) بيتم على دفعات، "
             "وكل دفعة يمكن التراجع عنها بالكامل.",
             "<b>Historical import</b> (old visits and money) runs in batches, "
             "and any batch can be rolled back in full."),
            ("<b>الأرشيف</b>: المريض اللي مابقاش بيجي من سنين بيتأرشف — بيخف عن "
             "القوائم والبحث ويرجع بضغطة لما يرجع.",
             "<b>Archive</b>: a patient inactive for years is archived — out "
             "of the lists and search, and back with one click when they "
             "return."),
            ("<b>إيقاف ملف لحين موافقة</b>: من ملف المريض ← «سجّل تنبيه مالي» — "
             "السبب مشكلة في الحساب أو مشكلة مع الأهل، و«منع مؤقت» بيوقف الحجز "
             "والتنويم المخطط لحد ما المدير المالي أو المدير المناوب (صلاحية "
             "«المدير المناوب» من المستخدمين) يوافق، وموافقته بتتسجّل باسمه. "
             "<b>الطوارئ عمرها ما بتتوقف</b> — التنبيه بيظهر بس. قايمة "
             "«الملفات الموقوفة» من المرضى، وتنبيه في الجرس للي منهم موجود النهارده.",
             "<b>A file on hold until a manager says</b>: patient file → «raise a "
             "financial note» — the account or the family; a hold stops bookings "
             "and planned admissions until the finance manager or the manager on "
             "duty (the «manager on duty» capability, under Users) says go ahead, "
             "recorded by name. <b>The emergency is never held</b> — the note "
             "only shows. «Files on hold» under Patients, and a bell for the "
             "ones here today."),
            ("<b>تحليل المرضى</b>: التوزيع بالنوع والعمر والفئة.",
             "<b>Patient analytics</b>: distribution by sex, age and "
             "category."),
        ],
    },
    {
        "key": "patient_file",
        "module": "patients",
        "capability": "patient_medical",
        "icon": "file-medical",
        "title": ("الملف الطبي الكامل", "The full medical file"),
        "lines": [
            ("الملف الطبي (الزيارات، التشخيصات، الروشتات، النمو، التطعيمات) "
             "مايفتحش غير لمن عنده صلاحية <b>الاطلاع على الملف الطبي</b>.",
             "The clinical file (visits, diagnoses, prescriptions, growth, "
             "vaccinations) opens only for whoever holds the <b>view medical "
             "file</b> capability."),
            ("الاستقبال بيشوف البيانات الأساسية اللي محتاجها للتسجيل والحجز "
             "والتحصيل — ومايشوفش الملف الطبي.",
             "Reception sees the basic details needed to register, book and "
             "collect — and not the clinical file."),
            ("<b>الحساسية والأمراض المزمنة بالدوسة</b>: أزرار جاهزة تحت كل "
             "خانة. وأزرار حساسية الأدوية مهمة بشكل خاص — بتكتب بالظبط الكلام "
             "اللي فاحص الروشتة بيعرفه، فالدوسة عليها هي اللي بتخلّي التحذير "
             "يظهر لما يتكتب دوا من نفس العائلة. الكتابة باليد ممكن الفاحص "
             "مايفهمهاش.",
             "<b>Allergies and long illnesses in one click</b>: ready chips "
             "under each box. The drug-allergy chips matter most — they write "
             "exactly the words the prescription checker recognises, so "
             "clicking one is what makes the warning appear when a medicine "
             "from that family is written. Typed by hand, the checker may not "
             "recognise it."),
            ("قوايم الحساسية غير الدوائية والأمراض المزمنة العيادة تقدر "
             "تعدّلها من «الإعدادات ← عبارات». حساسية الأدوية مابتتعدّلش من "
             "هناك عن قصد: بتيجي من الفاحص نفسه علشان الزرار والفحص عمرهم ما "
             "يبعدوا عن بعض.",
             "The non-drug allergy and long-illness lists are yours to edit "
             "under Settings → Phrases. The drug allergies are deliberately "
             "not editable there: they come from the checker itself, so the "
             "chip and the check can never drift apart."),
            ("<b>آخر كشف والجاي</b>: تحت اسم الطفل في ملفه سطر بيقول آخر مرة "
             "اتكشف إمتى ومع مين، والميعاد الجاي إمتى وليه — حجز موجود، أو متابعة "
             "طلبها الدكتور ولسه محدش جه، أو جرعة تطعيم — ولو الميعاد فات بيقول "
             "من كام يوم. وفي قايمة المرضى زرار «فاتهم ميعادهم» بيجيب الأطفال "
             "اللي الدكتور طلب يرجعوا واليوم فات ومحدش جه ولا اتحجز لهم.",
             "<b>Last check-up and the next</b>: under the child's name on the "
             "file, one line says when they were last seen and by whom, and when "
             "the next date is and why — a booking, a follow-up a doctor asked "
             "for that nobody has come for yet, or a vaccine dose — and how many "
             "days late it is when the date has passed. On the patient list, "
             "«Missed their date» shows the children a doctor asked back whose "
             "day has passed with nobody seen and nothing booked."),
            ("<b>ملف الطفل لمستشفى تانية</b>: من صفحة المريض «ملف FHIR كامل» "
             "بينزّل الملف كله بصيغة FHIR R4، و«ملخص IPS» بينزّل ملخص المريض "
             "الدولي (المشاكل والحساسية والأدوية الحالية والتطعيمات "
             "والنتائج) للمستشفى اللي هتشوف الطفل لأول مرة. تنزيل بس — "
             "مفيش حاجة بتتبعت — وكل تنزيل بيتسجّل: مين، ولمين، وأنهي صيغة.",
             "<b>The child's file for another hospital</b>: on the patient's "
             "page, \"Full FHIR file\" downloads the whole record as FHIR R4, "
             "and \"IPS summary\" downloads the International Patient Summary "
             "(problems, allergies, current medicines, immunisations and "
             "results) for a hospital meeting the child for the first time. "
             "A download only — nothing is sent — and every download is "
             "logged: who, whose record, and which shape."),
            ("<b>الربط مع الأنظمة التانية (FHIR)</b> (الإعدادات ← السياسات): المستشفى "
             "أو شركة التأمين تقرا ملف الطفل من نظامها — قراية بس، بمفتاح لكل جهة "
             "بيظهر مرة واحدة. الجهة بتقرا **بس** الأطفال اللي اتشاركوا معاها من "
             "ملفهم («شارك مع جهة (FHIR)» تحت «خيارات أخرى») ولحد تاريخ، الملخص "
             "الدولي أو الملف كامل حسب الجهة. كل قراية بتتسجّل، والمشاركة أو الجهة "
             "تتقفل في أي وقت. مقفولة لحد ما المدير يشغّلها.",
             "<b>Other systems (FHIR)</b> (Settings → Policies): a hospital or an "
             "insurer reads a child's record from its own system — read-only, with "
             "a key per receiver shown once. A receiver reads **only** the children "
             "shared with it from their file («Share with a receiver (FHIR)» under "
             "«More options») until a date: the patient summary or the whole "
             "record, as the receiver allows. Every read is recorded, and a share "
             "or a receiver can be stopped at any time. Off until the "
             "administrator turns it on."),
        ],
    },
    {
        "key": "appointments",
        "module": "appointments",
        "icon": "calendar-week",
        "title": ("المواعيد والدور", "Appointments & the queue"),
        "lines": [
            ("<b>الطابور وشاشة الاستقبال</b> (المواعيد ← «الطابور»): لكل دكتور "
             "النهارده مين جوه ومين اللي بعده، وزرار «اللي بعده» بينادي أول طفل "
             "وصل ولسه ما دخلش. «افتح شاشة الاستقبال» بتفتح صفحة للتلفزيون فيها "
             "الأرقام بس من غير أسامي، بتتحدّث لوحدها وبترن لما رقم جديد يتنادى. "
             "والدكتور لما يفتح الكشف بيتحسب إنه نادى الطفل. «ترتيب الكشف» (بالدور "
             "أو بالتوقيت) في الإعدادات ← العيادة. ولو العيادة بتبعت رسايل، "
             "«قرّب دورك» في شاشة الطابور (للمدير): رسالة واتساب واحدة للأهل "
             "لما يفضل قبلهم عدد تختاره، مقفولة لحد ما تفتحها.",
             "<b>The queue and the reception screen</b> (Appointments → «Queue»): "
             "for each doctor today, who is in and who is next, and «Next» calls "
             "the first child who has arrived and not gone in. «Open the "
             "reception screen» opens a page for a television with numbers only, "
             "no names; it refreshes itself and chimes when a new number is "
             "called. A doctor opening the visit counts as calling the child in. "
             "The consultation order (by number or by time) is in Settings → "
             "Clinic. Where the clinic sends messages, «your turn is near» is on "
             "the queue page (administrators): one WhatsApp message to the "
             "family once a number you choose are left before them, off until "
             "you turn it on."),
            ("<b>لوحة اليوم</b>: تنقّل بين الأيام والأطباء والعيادات، وغيّر حالة "
             "الموعد (منتظر / جاري / مكتمل / لم يحضر).",
             "<b>Day board</b>: move between days, doctors and clinics, and "
             "change each appointment's status (waiting / in progress / done / "
             "no-show)."),
            ("<b>أقرب موعد متاح</b> بيحسبه النظام من جداول عمل الأطباء ومدة "
             "الكشف.",
             "<b>First available slot</b> is computed from the doctors' "
             "schedules and the consultation length."),
            ("<b>منهم أونلاين:</b> في «جداول عمل الأطباء» جنب «أقصى عدد مرضى» تقدر تكتب كام مكان "
             "منهم للحجز من الموقع وبوابة الأهل (مثلاً أقصى ٣٠، منهم ١٠ أونلاين). الاستقبال بيحجز "
             "الباقي (٢٠)، وطلب الأهل الأونلاين بيتحجز في أماكن الأونلاين. ويوم الكشف نفسه، اللي "
             "فضل من أماكن الأونلاين بيتفتح للاستقبال والحالات اللي بتيجي من غير حجز علشان ما يضيعش "
             "مكان. وجنبها «الأونلاين يبدأ من»: الطبيب بيحدد الأهل يحجزوا أونلاين من أنهي ساعة (لو الحجز بالتوقيت، مثلاً من ٥:٠٠) أو من أنهي رقم (لو بالدور، مثلاً من رقم ١١)، واللي قبله للعيادة. سيبهم فاضيين لو مش عايز تقسيم — الحجز بيفضل زي ما هو.",
             "<b>Of them online:</b> in «Doctor schedules», next to «Max patients», write how many of "
             "those places are for booking from the website and the family's page (say max 30, of them "
             "10 online). The desk books the rest (20), and a family's online request books into the "
             "online places. On the day itself, whatever online left unused opens to the desk and the "
             "walk-ins, so no place is lost. Next to it, «Online starts at»: the doctor sets the time families "
             "book online from (booking by time, say from 5:00) or the turn number (booking by turn, say "
             "from turn 11); what comes before is the clinic's. Leave both empty for no split — booking "
             "stays as it was."),
            ("الترتيب <b>بالدور (رقم)</b> أو <b>بالتوقيت المحجوز</b> — اختيار "
             "المدير من الإعدادات؛ وفيه أولوية حجز للحالات الخاصة.",
             "Order by <b>queue number</b> or <b>booked time</b> — the admin "
             "chooses in Settings; special cases can be given priority."),
            ("زر <b>واتساب</b> على الموعد بيبعت للمريض تأكيد بالوقت ورقم الدور.",
             "The <b>WhatsApp</b> button sends the patient a confirmation with "
             "the time and queue number."),
            ("<b>طلبات المواعيد</b>: الأهل اللي بيطلبوا ميعاد بالتليفون أو "
             "الواتساب بيتسجّل طلبهم من «سجّل طلب» — لطفل عنده ملف، أو باسم "
             "ورقم للرد. <b>الطلب مش حجز</b>: مش ماسك ميعاد، ومفيش حاجة "
             "بتتقال للأهل غير لما الحجز يتعمل فعلاً. «احجز» بيفتح شاشة "
             "الحجز بكل مراجعاتها، و«اعتذر» لازم يتكتب معاه السبب.",
             "<b>Booking requests</b>: a family asking for an appointment by "
             "phone or WhatsApp is recorded under \"Take a request\" — for a "
             "child on file, or by a name and number to call back. <b>A "
             "request is not a booking</b>: it holds no slot, and nothing is "
             "said to the family until the booking is really made. \"Book\" "
             "opens the booking screen with all its checks, and \"Decline\" "
             "needs a reason."),
            ("<b>البطاقة جنب كل طلب</b>: سنّ الطفل وآخر زيارة والتطعيم الجاي، "
             "وتنبيه أحمر لو عنده ميعاد فعلاً، وجنبها <b>أقرب ميعاد فاضي</b> مع "
             "الدكتور المطلوب (أو أول دكتور فاضي). «احجز الميعاد ده» بيفتح شاشة "
             "الحجز والميعاد متعبّي — البطاقة بتقترح وإنت اللي بتحجز.",
             "<b>The card beside each request</b>: the child's age, last "
             "visit and next vaccine, a red warning if they already hold a "
             "booking, and beside it the <b>soonest free time</b> with the "
             "doctor asked for (or the first doctor free). \"Book this "
             "time\" opens the booking screen with it filled in — the card "
             "suggests, you book."),
            ("<b>الطارئ فوق</b>: الطلب اللي كلام الأهل فيه كلمة طوارئ (نفس "
             "قايمة صندوق الواتساب: تشنج، مش بيتنفس، ازرقاق…) بيطلع أول "
             "القايمة بالأحمر، والكلمة متعلّمة جوّه كلامهم — وبيبان التحذير "
             "وإنت لسه بتكتب. «مش طارئ» بتنزّله بضغطة، و«علّمه طارئ» بتطلّع "
             "طلب الكلمات فاتته، واسم اللي قال بيتسجّل. البرنامج بيرفع بس، "
             "ما بينزّلش، وما بيبعتش للأهل حاجة.",
             "<b>The urgent first</b>: a request whose words carry an "
             "emergency word (the WhatsApp inbox's own list: seizure, not "
             "breathing, turning blue…) goes to the top in red, the word "
             "marked in their words — and the warning shows while you are "
             "still typing. \"Not urgent\" takes it down in one click, and "
             "\"Mark urgent\" raises one the words missed; who said it is "
             "kept. The program only ever raises, and sends the family "
             "nothing."),
            ("<b>طلب من محادثة الواتساب</b>: من المحادثة نفسها «سجّل طلب ميعاد "
             "من المحادثة» — الطفل متختار، وكلام الأهل من آخر رد متنقل، ونوع "
             "الزيارة واليوم بضغطة. والمحادثة بتوريك الطلب واقف فين: اتسجّل، "
             "عند الدكتور، اتوافق، اتحجز.",
             "<b>A request from a WhatsApp chat</b>: from the chat itself, "
             "\"Take a booking request from this chat\" — the child already "
             "chosen, the family's words since the last reply copied, the "
             "visit type and the day one tap each. And the chat shows where "
             "the request stands: taken, with the doctor, approved, booked."),
            ("<b>«الأهل طالبين إيه — وتقدر تعمل إيه»</b> في المحادثة: البرنامج "
             "بيقرا كلامهم (إلغاء، تغيير ميعاد، النتيجة، الحساب) وبيقول لقطه "
             "منين، وبيحط قدامك اللي تقدر تعمله <b>بصلاحياتك انت</b>: الحجوزات "
             "الجاية وزرار «إلغاء» لو بتوصل للمواعيد، حالة التحاليل (لسه / "
             "الدكتور بيراجعها / جاهزة — <b>من غير أي قيمة</b>) لو بتوصل للمعمل "
             "أو الملف الطبي، والمتبقي على الأسرة لو بتحصّل. و«حطه في الرد» "
             "بيكتب الجملة في خانة الرد، وانت اللي بتراجع وتبعت. مفيش حاجة "
             "بتتبعت ولا بتتلغي لوحدها.",
             "<b>\u201cWhat the family asked \u2014 and what you can "
             "do\u201d</b> in the conversation: the program reads their words "
             "(cancel, another time, a result, their balance), says which "
             "word it caught, and puts in front of you what <b>your own "
             "permissions</b> let you do: the upcoming bookings and "
             "\u201cCancel\u201d if you reach the appointments, the tests' "
             "state (not out / with the doctor / ready \u2014 <b>never a "
             "value</b>) if you reach the laboratory or the medical file, and "
             "what the family owes if you work the till. \u201cPut it in the "
             "reply\u201d writes the sentence into the reply box; you check "
             "it and send it. Nothing is sent or cancelled on its own."),
            ("<b>«الاقتراح اتاخد كام مرة؟»</b> (زرار في شاشة الطلبات): كل طلب "
             "بيتحجز بيتسجّل جنبه الميعاد اللي البرنامج كان مقترحه، والاستقبال "
             "عمل بيه إيه — خده زي ما هو، ولا غيّر الساعة أو اليوم أو الدكتور. "
             "والشاشة بتوري النسبة لكل نوع زيارة. قياس بس، ما بيغيّرش الحجز.",
             "<b>\"How often is the suggestion kept?\"</b> (a button on the "
             "requests screen): every request booked keeps, beside it, the "
             "time the program suggested and what the desk did with it — "
             "kept it, or changed the time, the day or the doctor. The screen "
             "shows the share for each visit type. It only measures; booking "
             "is unchanged."),
            ("<b>مين يوافق على الطلب</b>: قاعدة العيادة «الاستقبال وبعده "
             "الدكتور» إلا لو اتغيّرت من الإعدادات. الاستقبال بيدوس «ابعته "
             "للدكتور»، والدكتور بيلاقيه فوق شاشته في «طلبات مستنية "
             "موافقتك» — يوافق (ومعاه ملاحظة لو حب) أو يعتذر بسبب — وبعدها "
             "بس الاستقبال يقدر يحجز، <b>ومع نفس الدكتور</b>.",
             "<b>Who approves a request</b>: the clinic's rule is \"reception, "
             "then the doctor\" unless changed in Settings. Reception presses "
             "\"Send to the doctor\", and the doctor finds it at the top of "
             "their screen under \"Requests waiting for your approval\" — "
             "approve (with a note if they like) or decline with a reason — "
             "and only then can reception book it, <b>with that same "
             "doctor</b>."),
            ("<b>كل طبيب ليه اختياره</b>: من «حسابي» الطبيب يسيب طلباته "
             "للاستقبال لوحده، أو يطلب إنه يوافق عليها حتى لو قاعدة العيادة "
             "الاستقبال بس. المدير يقدر يغيّرها من صفحة الطبيب؛ ومحدّش تاني. "
             "والموافقة ما بتتعملش غير من الطبيب اللي الطلب اتبعت له — مش "
             "طبيب تاني ولا الاستقبال ولا المدير.",
             "<b>Each doctor chooses</b>: under \"My profile\" a doctor can "
             "leave their requests to reception alone, or ask to approve them "
             "even where the clinic's rule is reception only. The admin can "
             "change it from the doctor's page; nobody else can. Only the "
             "doctor the request was sent to can approve it — not another "
             "doctor, not reception, not the admin."),
            ("<b>ميعاد واحد لطفل واحد</b>: لو مكتبين حجزوا نفس الدكتور في "
             "نفس الوقت في نفس اللحظة، واحد بس بياخده والتاني بيتقال له إن "
             "الميعاد اتاخد. ورجوع موعد ملغي أو «لم يحضر» لـ«محجوز» بيتأكد "
             "الأول إن وقته لسه فاضي — ولو اتاخد بيطلب منك تختار وقت جديد.",
             "<b>One slot, one child</b>: if two desks book the same doctor "
             "at the same time at the same moment, one gets it and the other "
             "is told the time is gone. Bringing a cancelled or missed "
             "booking back to \"scheduled\" first checks its time is still "
             "free — and if it was given away, asks you to choose a new "
             "one."),
        ],
    },
    {
        "key": "visits",
        "module": "visits",
        "icon": "clipboard2-pulse",
        "title": ("الزيارة والكشف", "The visit"),
        "lines": [
            ("<b>محطة الطبيب</b> (الزيارات ← المحطة): طابور النهارده لحظياً، "
             "نادِ المريض التالي، ابدأ وأنهِ الزيارة من نفس الشاشة.",
             "<b>Doctor's station</b> (Visits → Station): today's queue live, "
             "call the next patient, start and end the visit from one screen."),
            ("<b>العلامات الحيوية</b> (وزن/طول/محيط رأس/حرارة/نبض/تنفس/تشبّع) "
             "مع حساب BMI فوري — والقياسات بتروح لمخطط النمو أوتوماتيك.",
             "<b>Vitals</b> (weight, height, head circumference, temperature, "
             "pulse, respiration, saturation) with instant BMI — and the "
             "measurements flow into the growth chart automatically."),
            ("<b>منحنيات Fenton للخُدَّج (٩ ديسمبر):</b> بتتضاف لمخطط النمو نفسه كمرجع في قايمة «المرجع» جنب "
             "WHO وCDC — Fenton 2013 و2025 كل واحد لوحده ومن غير خلط. Fenton 2025 جاية مع البرنامج على طول (من "
             "١٤ ديسمبر)، ولو العيادة عايزة Fenton 2013 أو نسخة أحدث من الملف الرسمي (www.ucalgary.ca/fenton) "
             "المدير يحمّلها من <b>مخططات النمو ← جداول Fenton للخُدَّج</b>، ونسختها هي اللي بتتستعمل. المحور هو العمر بعد آخر دورة بالأسابيع (عمر الحمل + الأيام من "
             "الولادة)، والخطوط P3 وP10 وP25 وP50 وP75 وP90 وP97، ووزن الولادة عند عمر حمله، وتحت منحنى الوزن "
             "زيادة الوزن بين كل وزنين بالجم/كجم/يوم (Patel). بعد آخر أسبوع في الملف الطفل بيتقري على WHO بالعمر "
             "المصحّح. قبل الاعتماد قارن ٣ قياسات بالآلة الحاسبة الرسمية.",
             "<b>Fenton charts for the preterm (9 Dec):</b> added to the growth chart itself as a reference in the "
             "«Reference» list beside WHO and CDC — Fenton 2013 and 2025 each on its own, never mixed. Fenton 2025 "
             "comes with the program (since 14 Dec); for Fenton 2013, or a newer copy of the official file "
             "(www.ucalgary.ca/fenton), the admin loads it from <b>Growth charts → Fenton preterm tables</b>, and "
             "the clinic's copy is the one used. The axis is postmenstrual age in weeks (gestation plus days since birth), the lines P3, "
             "P10, P25, P50, P75, P90 and P97, the birth weight at its gestation, and under the weight chart the "
             "gain between each two weights in g/kg/day (Patel). Past the file's last week the child is read on WHO "
             "at corrected age. Before relying on it, compare 3 measurements with the official calculator."),
            ("<b>التشخيص ICD-10</b> ببحث فوري بالاسم أو الكود، عربي أو "
             "إنجليزي، مع تصنيف أولي/ثانوي/نهائي.",
             "<b>ICD-10 diagnosis</b> with instant search by name or code, in "
             "Arabic or English, classified primary / secondary / final."),
            ("<b>تنبيهات الأمان</b>: الحساسية والتداخلات الدوائية وشريط "
             "العلامات الحمراء بيظهروا قدام الطبيب في الزيارة نفسها.",
             "<b>Safety alerts</b>: allergies, drug interactions and the "
             "red-flag banner appear in front of the doctor inside the visit "
             "itself."),
            ("<b>طلبات التحاليل والأشعة</b> وتسجيل نتائجها من «الزيارات ← "
             "النتائج».",
             "<b>Lab and imaging requests</b> and their results, under "
             "Visits → Results."),
            ("<b>شاشة الكشف هادية من أولها:</b> التحاليل اللي اتطلبت في زيارة "
             "قبل كده ولسه نتيجتها ما جاتش في سطر واحد مطوي بينوّر بعددها — "
             "اسأل الأهل عليها؛ ولو ملف وصل على الواتساب السطر بيقول كده والطلب "
             "بتاعه بيتفتح لوحده. وتحت: تعليمات التمريض، المتابعة، الرعاية بعد "
             "الزيارة، تحويل للطوارئ، وتحويل لطبيب في صف بلاطات — دوس على "
             "البلاطة يفتح صندوقها، واللي فيها حاجة بتقول على البلاطة (اتبعت، "
             "تاريخ، اتحوّل)، والطفل المحوّل ليك بتنادي وبتفتح لوحدها. تلخيص "
             "الزيارة بالـ AI في شريط لوحده تحتهم. و«عدّل العبارات» جنب "
             "البيانات السريرية بيودّيك لشاشة العبارات.",
             "<b>The visit screen is calm at first:</b> tests asked for at an "
             "earlier visit that still have no result sit on one folded line "
             "that pulses with their count — ask the family about them; when a "
             "file came on WhatsApp the line says so and that order opens by "
             "itself. Below: nurse instructions, follow-up, after-visit care, "
             "ER referral and referral to a doctor are one row of tiles — tap a "
             "tile to open its box, and a tile that already holds something "
             "says so (sent, a date, referred); a child referred to you calls "
             "and opens by itself. The AI visit summary has its own strip "
             "under them. «Edit phrases» beside the clinical findings takes "
             "you to the phrases screen."),
            ("<b>عبارات جاهزة</b> قابلة للتعديل بتقلّل الكتابة، وملخص الزيارة "
             "بيتطبع أو بيتحفظ كصورة.",
             "<b>Editable quick phrases</b> cut the typing, and the visit "
             "summary prints or saves as an image."),
            ("<b>كشوف جاهزة لكل شكوى:</b> اكتب الشكوى والفحص والخطة مرة لالتهاب "
             "الحلق مثلاً ودوس «احفظ الكشف كقالب»، واربط بيه روشتة جاهزة لو حبيت. "
             "المرة الجاية ضغطة على اسمه فوق خانة الشكوى بتكتب في الخانات "
             "الفاضية بس — واللي انت كاتبه بيفضل زي ما هو — وبيظهر زرار «اكتب "
             "الروشتة من» يفتح الروشتة جاهزة. تتعدّل أو تتشارك من «الكشوف الجاهزة».",
             "<b>A ready visit for each complaint:</b> write the complaint, "
             "examination and plan once — for a sore throat, say — press «Save "
             "the visit as a template», and link a ready prescription if you like. "
             "Next time one press on its name above the complaint box writes into "
             "the empty boxes only — what you wrote stays — and «Write the "
             "prescription from» opens the prescription ready. Edit or share them "
             "under «Ready visits»."),
            ("<b>والكشف الجاهز بيشيل كمان التحاليل والمتابعة وتعليمات الأهل:</b> "
             "علّم «ومعاه التحاليل والمتابعة وتعليمات الأهل» وانت بتحفظه، أو ضيفهم "
             "من «الكشوف الجاهزة» (ومعاهم قالب لوح التخصص لو عندك). لما تختاره في "
             "كشف بيظهروا بعلامة صح — شيل اللي مش عايزه — و<b>مفيش حاجة بتتطلب إلا "
             "لما تدوس «حفظ»</b>: التحليل المطلوب خلاص ما بيتطلبش تاني، والمتابعة "
             "وتعليمات الأهل بيتكتبوا بس لو فاضيين.",
             "<b>A ready visit also carries tests, the follow-up and the family's "
             "instructions:</b> tick «with the tests, follow-up and family "
             "instructions» when saving it, or add them under «Ready visits» "
             "(with your specialty panel's template if you have one). Chosen on a "
             "visit, they appear ticked — untick what you do not want — and "
             "<b>nothing is ordered until you press «Save»</b>: a test already "
             "ordered is not ordered twice, and the follow-up and the family's "
             "instructions are written only where empty."),
            ("<b>«عادتك مع التشخيص ده»:</b> بعد ما تكتب التشخيص بيظهر تحته شريط "
             "باللي بتطلبه وبتكتبه عادةً معاه (10 زيارات فأكتر والطلب في 60% منهم؛ "
             "الباهت أحياناً). ضغطة على التحليل بتطلبه، وعلى الدوا بتكتبه بالتكرار "
             "والمدة المعتادين و<b>الجرعة من وزن الطفل النهارده</b> — وفحص الحساسية "
             "والتداخلات شغال زي ما هو. «×» = مش عايز ده، ما يظهرش تاني. لو زياراتك "
             "بالتشخيص قليلة بيظهر «زملاءك في القسم» بعدد ونسبة من غير أسماء. "
             "<b>محدش غيرك بيشوف عاداتك</b>؛ وصفحة «عاداتي» (من «الكشوف الجاهزة») "
             "فيها عاداتك واستخدامك للشريط، والمدير بيعدّل الحد منها. "
             "<b>الشريط بيتعلم منك:</b> لما التشخيص يبقى ليه أكتر من 10 زيارات، آخر 10 "
             "هما اللي بيقرروا (لو غيّرت علاجك يظهر في أسابيع، واللي بطّلته يختفي)؛ "
             "الاقتراح اللي بتعدّيه كتير بيبهت ويروح الآخر، واللي بتكتبه منه بيطلع الأول؛ "
             "ولو عندك زيارات كفاية مع أطفال في سن الطفل ده بتشوف عاداتك معاهم بالذات. "
             "وقّف الماوس على أي اقتراح يقولك ليه بالأرقام.",
             "<b>«Your habit with this diagnosis»:</b> once you write the diagnosis, "
             "a strip under it shows what you usually order and write with it (10 "
             "visits or more and the item in 60% of them; faded for sometimes). One "
             "press on a test orders it; on a medicine writes it with the usual "
             "frequency and duration and <b>the dose from the child's weight today</b> "
             "— the allergy and interaction checks run as always. «×» = not this, "
             "never shown again. With few visits of your own it shows «your "
             "colleagues» as a count and a share, no names. <b>Nobody else sees "
             "your habits</b>; «My habits» (under «Ready visits») lists them with "
             "how much you use the strip, and the administrator sets the threshold "
             "there. <b>The strip learns from you:</b> past 10 visits of a diagnosis "
             "the last 10 decide (a changed treatment shows in weeks, one you "
             "stopped fades out); a suggestion you keep passing by fades and goes "
             "last, one you write from it comes first; and with enough visits of "
             "children this child's age you see your habits with them. Hover any "
             "suggestion to see why, in numbers."),
            ("<b>«عادتك» في الطوارئ:</b> في صفحة حضور الطفل، لما التشخيص يتكتب في «اكتب الكشف»، "
             "بيظهر نفس الشريط بعادات الطبيب اللي فاتح الصفحة — أي طبيب من بتوعنا في الشيفت، "
             "كل واحد بعاداته هو — من أوامره هو في الطوارئ: التحاليل، والأدوية بطريقة إعطائها "
             "المعتادة (بخاخة، وريد، عضل…) والجرعة من وزن الطفل النهارده. الضغطة بتكتب أمر "
             "بتاعنا من نفس الصفحة، فالحساسية والتداخلات والجرعة بتتراجع زي ما هي. الأمر "
             "اللي اتلغى وروشتة الطبيب اللي من برّه مش بيتعدّوا عادة. وفي «عاداتي» عادات "
             "الطوارئ ليها علامة لوحدها.",
             "<b>«Your habit» in emergency:</b> on the child's attendance page, once the "
             "diagnosis is written under «Write the visit», the same strip shows the habits "
             "of the doctor looking at the page — any of our doctors on the shift, each his "
             "own — from his own emergency orders: the tests, and the medicines with their "
             "usual route (nebuliser, IV, IM…) and the dose from today's weight. A press "
             "writes our order from the same page, so the allergy, interaction and dose "
             "checks run as always. A cancelled order and an outside doctor's paper are not "
             "a habit. «My habits» marks the emergency ones."),
            ("<b>«عادتك» في الداخلي:</b> في ملف الإقامة (تبويب العلاج)، لما يكون فيه تشخيص على "
             "زيارة الإقامة والطفل على سرير في الداخلي، بيظهر الشريط بعادات الطبيب اللي فاتح الملف "
             "من الإقامات اللي خلصت: التحاليل، والأوامر الثابتة بطريقة إعطائها وكل كام ساعة. "
             "الضغطة بتكتب الأمر من نفس فورمة الإقامة بالجرعة من وزن النهارده. وفي العناية "
             "المركزة والحضّانة نفس الشريط، بس كل وحدة بعاداتها هي (حسب وحدة سرير الطفل): أوامر "
             "الحضّانة لطفل مولود غير أوامر الداخلي بنفس التشخيص.",
             "<b>«Your habit» on the ward:</b> on the stay (treatment tab), when the stay's visit "
             "has a diagnosis and the child is in a ward bed, the strip shows the habits of the "
             "doctor looking at it, from stays that ended: the tests, and the standing orders with "
             "their route and every how many hours. A press writes the order through the stay's "
             "own form with the dose from today's weight. Intensive care and the incubators have "
             "the same strip, each unit with its own habits by the unit of the child's bed: a "
             "newborn's orders are not a ward child's with the same diagnosis."),
            ("<b>تكرار روشتة المرض المزمن:</b> جنب كل مشكلة نشطة في قايمة مشاكل "
             "المريض زرار «كرر آخر روشتة» — في الكشف وفي شاشة الروشتة. بيفتح روشتة "
             "جديدة فيها نفس الأدوية: اللي جرعته بالوزن بتتحسب من جديد على وزن "
             "النهارده ومكتوب جنبه لو اتغيرت وكانت كام وعلى أنهي وزن، واللي جرعته مش "
             "بالوزن بيفضل زي آخر مرة. آخر وزن في الملف بيظهر بتاريخه، ولو قديم مش "
             "بيتحط غير لما تدوس «استخدم الوزن ده». وفحص الحساسية والتداخلات شغال عادي.",
             "<b>Repeating a long-term prescription:</b> beside each active "
             "problem on the patient's problem list is «Repeat last prescription» — "
             "on the visit and on the prescription screen. It opens a new "
             "prescription with the same medicines: one dosed by weight is worked "
             "out again on today's weight and says when it changed, what it was and "
             "on which weight; one not dosed by weight keeps last time's dose. The "
             "latest weight on file shows with its date, and an old one is used only "
             "when you press «Use this weight». Allergy and interaction checks run "
             "as usual."),
            ("<b>أدوات التقييم جوه الكشف:</b> تحت خانة الفحص «أدوات التقييم»: درجة "
             "الخانوق (Westley)، ودرجة الجفاف (Clinical Dehydration Scale)، ودرجة الحلق "
             "(Centor / McIsaac). علّم اللي شايفه والبرنامج بيجمع الدرجة وبيكتب الفئة "
             "لو المرجع نفسه بيحددها — والنتيجة درجة مش قرار. المرجع مكتوب تحت كل "
             "أداة، وآخر درجة من زيارة قبل كده جنبها، وزرار «اكتبها في الفحص». الدرجة "
             "الكاملة بتتحفظ مع الكشف وبتطلع في منحنيات المريض.",
             "<b>Assessment tools in the visit:</b> under the examination box, "
             "«Assessment tools»: the Westley croup score, the Clinical Dehydration "
             "Scale and the Centor / McIsaac sore-throat score. Mark what you see; "
             "the score is added up, with its band where the source itself defines "
             "one — a score, not a decision. The source is written under each tool, "
             "the last score from an earlier visit beside it, and «Write it in the "
             "examination» adds it to the text. A finished score is saved with the "
             "visit and shows in the patient's curves."),
            ("<b>أدوات بترخيص (c-ACT وACT للربو):</b> صياغة أسئلتها محمية بحقوق، "
             "فالبرنامج فيه شكلها بس (عدد الأسئلة ونقط كل إجابة). لو العيادة معاها "
             "ترخيص، المدير بيكتب النص الرسمي وصاحب الترخيص من «الإعدادات ← أدوات "
             "بترخيص»، والأداة بتظهر في «أدوات التقييم» زي التانيين. من غير كده "
             "بتفضل مخفية.",
             "<b>Licensed tools (c-ACT and ACT for asthma):</b> their wording is "
             "copyrighted, so the program carries only their shape (how many "
             "questions, each answer's points). If the clinic holds a licence, an "
             "administrator enters the official text and the licence holder under "
             "«Settings → Licensed tools», and the tool appears among the assessment "
             "tools like the others. Until then it stays hidden."),
            ("<b>تحويل لطبيب:</b> تحت «تحويل للطوارئ» في الكشف: «حوّل لطبيب» — "
             "لطبيب جوه العيادة من القايمة (بيلاقي الطفل عنده في «محوّلين ليك» وعلى "
             "زيارة الطفل لما يفتحها، ومعاه زرار حجز)، أو لطبيب بره باسمه وتخصصه "
             "ومكانه (بيتحفظ في دفتر العيادة ويتختار المرة الجاية). السبب مطلوب. "
             "«خطاب التحويل» بيتطبع بقالب الروشتة وفيه الشكوى والفحص والتشخيص "
             "والأدوية والحساسية، وللطبيب اللي بره ورقة رد تحت. وعلامة «في الروشتة» "
             "بتكتب «محوّل إلى د. …» على روشتة الكشف. الرد بيرجع للطبيب اللي حوّل "
             "يراجعه — من الكشف أو من شاشة الإحالات.",
             "<b>Referral to a doctor:</b> under «Emergency referral» on the visit: "
             "«Refer to a doctor» — to a doctor in the clinic, picked from the list "
             "(they find the child under «Referred to you» and on the child's visit "
             "when they open it, with a booking button), or to a doctor outside, by "
             "name, specialty and place (kept in the clinic's book for next time). "
             "The reason is required. «Referral letter» prints on the prescription "
             "layout with the complaint, examination, diagnosis, medicines and "
             "allergies, and a reply slip for an outside doctor. Ticking «on the "
             "prescription» prints «Referred to Dr. …» on the visit's prescription. "
             "The reply comes back to the referring doctor to review — on the visit "
             "or on the referrals screen."),
            ("<b>الإملاء بالصوت:</b> مقفول لحد ما الإدارة تفتحه من الإعدادات (جنب "
             "المساعد الذكي)، لأن المتصفح بيبعت الصوت لخدمة جوجل علشان يحوّله لكلام. "
             "لما يتفتح، تحت الشكوى والفحص وقصة الحالة زرار «إملاء»: اضغط واتكلم، "
             "واضغط تاني توقف، و«ع / EN» بيغيّر اللغة. الكلام بيتضاف آخر الخانة — "
             "راجعه قبل الحفظ. بيشتغل في كروم وإيدج.",
             "<b>Voice dictation:</b> off until the administration switches it on "
             "in Settings (beside the assistant), because the browser sends the "
             "voice to Google's speech service. Once on, the complaint, examination "
             "and case history have a «Dictate» button: press and speak, press "
             "again to stop; the language button beside it switches Arabic and English. The words are added at "
             "the end of the box — check them before saving. Works in Chrome and "
             "Edge."),
            ("<b>اختصارات الكيبورد:</b> في الكشف Ctrl+S بيحفظ (حتى وانت بتكتب)، "
             "وR روشتة، وC شهادة، وB حجز متابعة؛ وفي الروشتة Ctrl+S حفظ وطباعة وP "
             "طباعة. اضغط ? (أو زرار الكيبورد تحت) تشوف اختصارات الصفحة. الحروف "
             "بتشتغل والكيبورد عربي، ومش بتشتغل وانت في خانة كتابة، ولو فيه كلام "
             "ما اتحفظش بتسأل قبل ما تسيب الصفحة.",
             "<b>Keyboard shortcuts:</b> on the visit, Ctrl+S saves (even while "
             "typing), R opens a prescription, C a certificate, B a follow-up "
             "booking; on the prescription, Ctrl+S saves and prints and P prints. "
             "Press ? (or the keyboard button below) to see the page's shortcuts. "
             "Letters work with the keyboard on Arabic, not inside a box, and ask "
             "before leaving the page when something typed is not saved."),
            ("<b>رسايل للأهل بعد الكشف:</b> تحت «تعليمات المتابعة» في الكشف: «ابعت "
             "التعليمات للأهل» بيبعت كلام الطبيب نفسه دلوقتي — على القناة اللي الأهل "
             "بيكلمونا منها لو الرد لسه مسموح فيها، وإلا على واتساب. و«فكّرهم بميعاد "
             "المتابعة» بيتجدول قبلها بيوم، ولو حجزوا أو جم قبلها ما بيتبعتش. و«اسأل "
             "على الطفل بعد … يوم» بيبعت «عامل إيه؟»، والرد بيدخل صندوق خدمة العملاء. "
             "التذكير والسؤال محتاجين الإرسال التلقائي شغال من إعدادات واتساب، ونصوصهم "
             "بتتعدل من قوالب الرسايل.",
             "<b>Messages to the family after the visit:</b> under «Follow-up "
             "instructions» on the visit: «Send the instructions to the family» "
             "sends the doctor's own words now — on the channel the family writes "
             "from when a reply is still allowed there, otherwise WhatsApp. «Remind "
             "them of the follow-up» is queued a day before, and is not sent if they "
             "have booked or come. «Ask how the child is after … days» sends «how is "
             "he doing?», and the answer lands in the customer-service inbox. The "
             "reminder and the check-in need automatic sending switched on in the "
             "WhatsApp settings; their wording is edited in the message templates."),
            ("<b>الشهادات من الكشف:</b> زرار «شهادة من الكشف» تحت الكشف بيطلّع إجازة "
             "مرضية / عدم حضور، أو شهادة لياقة طبية، أو تقرير مختصر للزيارة — "
             "بالعربي أو الإنجليزي. الاسم والسن والتاريخ بييجوا من الكشف، والطبيب "
             "بيكتب عدد الأيام أو الغرض بس. التشخيص ما بيظهرش غير لو الأهل "
             "وافقوا. كل شهادة ليها رقم وبتتسجل في ملف المريض (تاب الروشتات) بمين "
             "طلّعها وإمتى، وتتطبع تاني بنفس الكلام، وتتلغي بسبب ومش بتتمسح. وبتتطبع "
             "على نفس قالب روشتة الطبيب (الترويسة والتوقيع والختم والمقاس) بخط Cairo، "
             "واللي جاي من الكشف بيتطبع بخط تقيل. ونص كل نوع بيتعدّل من «الإعدادات ← "
             "نصوص الشهادات»: الكلام بتكتبه زي ما تحب، والاسم والسن والتواريخ مربعات "
             "ثابتة بتتحط بزرار.",
             "<b>Certificates from the visit:</b> «Certificate from the visit» "
             "under the visit issues a sick leave / absence, a medical fitness "
             "certificate or a short visit report — in Arabic or English. The "
             "name, age and date come from the visit; the doctor writes only the "
             "days or the purpose. The diagnosis appears only if the family agreed. "
             "Each certificate has a number and is kept in the patient's file "
             "(prescriptions tab) with who issued it and when; it reprints with "
             "the same words and is cancelled with a reason, never deleted. It "
             "prints on the doctor's prescription layout (letterhead, signature, "
             "stamp, size) in Cairo, with what came from the visit in bold. The "
             "wording of each kind is edited under «Settings → Certificate "
             "wording»: type the words freely; the name, age and dates are fixed "
             "blocks added with a button."),
            # Added with the feature. A suggestion the doctor cannot find
            # is a switch the clinic pays for and nobody uses.
            ("<b>اقتراح التشخيص.</b> في تاب التشخيصات، زرار «اقترح تشخيصات» "
             "بياخد الشكوى والفحص والعلامات الحيوية ويرجّع أسماء تشخيصات — "
             "والكود بييجي من تصنيف البرنامج نفسه، مش من المساعد. الاقتراح "
             "بيملّي نفس الفورم اللي بتملاه بإيدك، والبحث زي ما هو، ومحدش "
             "بيتحفظ غير لما تدوس «أضف». مقفول لحد ما الإعدادات ← الذكاء "
             "الاصطناعي تفتحه.",
             "<b>Diagnosis suggestions.</b> On the diagnoses tab, "
             "\u201csuggest\u201d takes the complaint, the examination and "
             "the vitals and returns diagnosis <i>names</i> \u2014 the code "
             "comes from the program's own classification, never from the "
             "assistant. A suggestion fills the same form you fill by hand, "
             "the search is unchanged, and nothing is saved until you press "
             "add. Off until Settings \u2192 AI turns it on."),
            ("<b>ورقة فيها كذا تحليل.</b> لو الأهل جابوا ورقة نتايج (صورة أو "
             "PDF) فيها أكتر من تحليل من اللي مستنيين: في «نتايج مستنية» اختار "
             "الورقة أو ارفعها ودوس «اقرا ووزّع». المساعد بيقرا الورقة مرة واحدة "
             "ويحط اللي لقاه قدام كل تحليل مستني، في صفحة واحدة جنب الورقة. "
             "بتراجع، وتعلّم على اللي عايز تحفظه، ومحدش بيتحفظ غير لما تدوس "
             "«احفظ» — وكل تحليل بيتحكم عليه بمعدّلات المعمل زي ما بتكتبه بإيدك. "
             "محتاج الذكاء الاصطناعي مفتوح وموافقة العيادة على إرسال ورق الأطفال.",
             "<b>One paper with several tests.</b> When a family brings one "
             "result paper (an image or a PDF) with several of the tests still "
             "waiting: under the waiting results, pick the paper or upload it "
             "and press \u201cread and spread\u201d. The assistant reads it once "
             "and puts what it found under each waiting test, on one page beside "
             "the paper. You check, tick the ones to keep, and nothing is saved "
             "until you press save \u2014 each test judged against the lab's "
             "ranges exactly as if typed by hand. Needs the AI switched on and "
             "the clinic's consent to send children's papers."),
        ],
    },
    {
        # Opt-in, so `visible_to` keeps this away from every clinic that has
        # not switched the module on. A general paediatric practice has no
        # specialty section on its consultation screen and is not taught one.
        "key": "panels",
        "module": "panels",
        "icon": "clipboard-data",
        "title": ("قوالب التخصصات", "Specialty panels"),
        "lines": [
            ("<b>التقييمات</b> (من ملف الطفل ← «التقييمات»): تقييم جديد بنوعه — "
             "فرط الحركة، والتوحد، والنمو والتطور، والذكاء، والذاكرة، واللغة، وصعوبات "
             "التعلم، والسلوك، والوظائف التنفيذية، والانتباه، والمهارات التكيفية، "
             "والتناسق الحركي، والقلق والمزاج، واللزمات، والنوم، والصداع، والصرع — "
             "بيفتح بشكل جاهز من الجايدلاين "
             "والمرجع جنب كل جزء: نوع التقييم، مصادر المعلومات، المعايير، الأدوات "
             "(Vanderbilt للأهل والمدرس، وConners وWISC وغيرهم من تقريرهم الرسمي، "
             "وCPT من الجهاز)، الحاجات المصاحبة، الانطباع والتوصيات وميعاد المتابعة. "
             "البرنامج بيجمع بس، و«وصل لمعيار المقياس» بيظهر لما تعليمات تصحيح "
             "الأداة نفسها محددّة الرقم — معيار فرز مش تشخيص. الأخصائي (بصلاحية "
             "«كتابة التقييمات») يحفظ مسودة ويبعتها، والدكتور يكتب كلمته ويعتمد، "
             "والتقرير بيتطبع، وجنبه القيم اللي فاتت لنفس الأداة. و«عدّل الشكل» "
             "بيخلي العيادة تضيف أو تشيل بند، وتحدد الأدوات اللي بتظهر، وتضيف أداة "
             "بتستخدمها، وترجع للأصلي بدوسة — والتقييم القديم بيفضل على شكله.",
             "<b>Assessments</b> (the child's file → «Assessments»): a new one "
             "by its kind — ADHD, autism, development, IQ, memory, language, learning "
             "difficulties, behaviour, executive functions, attention, adaptive skills, "
             "motor coordination, anxiety and mood, tics, sleep, headache, seizures — "
             "opens on a form from the guideline with "
             "the source beside each part: kind, sources of information, "
             "criteria, tools (Vanderbilt parent and teacher; Conners, WISC and "
             "others from their official report; CPT from the device), coexisting "
             "conditions, impression, recommendations and follow-up. The program "
             "adds up only, and «meets the scale's criterion» shows where the "
             "tool's own scoring instructions set the figure — screening, not a "
             "diagnosis. A specialist (holding «writing assessments») saves a "
             "draft and sends it; the doctor writes a note and approves; the "
             "report prints with the same tool's earlier values. «Edit the form» "
             "lets the clinic add or remove lines, choose which tools show, add "
             "a tool of its own, and go back to the default — an old assessment "
             "keeps its form."),
            ("<b>مدى التقدم أو التأخر</b>: في تقييمات النمو واللغة والحركة والمهارات التكيفية "
             "بتكتب العمر النمائي لكل مجال بالشهور، والبرنامج بيحسب عمر الطفل يوم التقييم ويقول "
             "«متأخر كام شهر» أو «متقدم» والنسبة، ويرسمها عمدان قصاد عمره — ومن تاني تقييم بيقول "
             "اكتسب كام شهر في المدة اللي عدّت. وكل درجة جنبها اللي قبلها لنفس الأداة ورسمها، "
             "وسهم «اتحسّن» أو «اتراجع» حسب تصميم المقياس (في عدد الأعراض الأقل أحسن، وفي الدرجة "
             "المعيارية الأعلى أحسن). «ملف التطور» في أول صفحة تقييمات الطفل بيجمع آخر تقييم من كل "
             "نوع. ونفس الرسم في التقرير المطبوع واللي بيروح للأهل. حساب من اللي اتكتب — التفسير "
             "للمختص.",
             "<b>How far along</b>: on development, language, motor and adaptive assessments you "
             "type each domain's developmental age in months; the program takes the child's age on "
             "the day and says how many months behind or ahead, with the ratio, drawn as bars "
             "against the real age — and from the second assessment, the months gained in the time "
             "that passed. Every score sits beside the same tool's earlier ones with its line, "
             "marked improved or worsened as the scale is built (fewer symptoms is better; a "
             "higher standard score is better). The «Progress file» at the top of the child's "
             "assessments gathers the latest of each kind. The same drawing is on the printed "
             "report and the family's page. Arithmetic on what was written — the reading is the "
             "clinician's."),
            ("<b>التقرير للأهل</b> (التقييم بعد اعتماد الدكتور ← «ابعت للأهل على الواتساب»): "
             "لو العيادة أون لاين بيروح لينك بيطلب تاريخ ميلاد الطفل، وبيخلص بعد أيام لينكات "
             "المعمل، وبيتقفل بعد ٥ محاولات غلط؛ ولو مش أون لاين بيروح ملف التقرير نفسه. "
             "التقرير عربي وإنجليزي بزرار، وبيتطبع، وفيه الدرجات زي ما المختص كتبها وكلمة "
             "الدكتور — مفيش تفسير من البرنامج. و«نزّل ملف التقرير» لو عايز تبعته بإيدك. "
             "المسودة عمرها ما بتتبعت.",
             "<b>Report to the family</b> (the assessment once the doctor approved it → "
             "«Send to the family on WhatsApp»): when the clinic is online a link goes that asks "
             "the child's date of birth, ends after the lab links' days and locks after 5 wrong "
             "tries; when it is not, the report itself goes as a file. The report is in Arabic "
             "and English with a switch, prints, and holds the scores as the specialist wrote "
             "them and the doctor's word — no reading by the program. «Download the report "
             "file» to send it by hand. A draft never goes."),
            ("<b>استبيانات الأهل والمدرس</b> («التقييمات اللي مستنية اعتماد» ← «الاستبيانات»): "
             "البرنامج فيه شكل Vanderbilt (أهل ومدرس) وM-CHAT-R وSDQ وSNAP-IV وSCARED بس — "
             "عدد الأسئلة ونقطها وإزاي كل جزء بيتحسب. الأسئلة نفسها العيادة بتكتبها من "
             "نسختها المرخّصة، وبتكتب صاحب الإذن (Vanderbilt وM-CHAT وSDQ محتاجين إذن "
             "مكتوب من أصحابهم)، والدكتور بيفتح الاستبيان. بعدها في التقييم: «على "
             "التابلت دلوقتي»، أو «ابعت لينك» على الواتساب لو العيادة أون لاين، أو «اطبعه "
             "ورق» وبعدين «دخّل الإجابات من الورقة». اللي بيملا بيشوف الأسئلة بس، والدرجات "
             "بتدخل التقييم لما المختص يدوس «حط الدرجات في التقييم».",
             "<b>Family and teacher questionnaires</b> («Assessments waiting for approval» → "
             "«Questionnaires»): the program carries only the shape of Vanderbilt (parent and "
             "teacher), M-CHAT-R, SDQ, SNAP-IV and SCARED — how many questions, their points "
             "and how each part is counted. The clinic types the questions from its licensed "
             "copy and names the permission holder (Vanderbilt, M-CHAT and SDQ need written "
             "permission from their owners), and a doctor opens the questionnaire. Then, on "
             "the assessment: «On the tablet now», «Send a link» on WhatsApp when the clinic "
             "is online, or «Print on paper» and later «Enter the answers from paper». "
             "Whoever fills it sees the questions only, and the scores enter the assessment "
             "when the specialist presses «Put the scores in the assessment»."),
            ("<b>عدّل التخصص</b> (قوالب التخصصات ← «عدّل» جنب كل تخصص): ضيف خانة "
             "بنوعها (رقم، اختيار من قايمة، نعم/لأ، تاريخ، نص قصير)، خبّي خانة، غيّر "
             "اسمها بالعربي والإنجليزي، ورتّبها لفوق ولتحت. لكل رقم: الوحدة، وأقل "
             "وأعلى رقم معقول — والحفظ بيرفض رقم برّه المدى ويقولك — وكام رقم بعد "
             "العلامة، ويترسم منحنى ولا لأ، وينفع عليه تنبيه ولا لأ (والرقم نفسه "
             "بيتكتب في «أرقام تنبيهات التخصصات»). و«بنقيسه إزاي» سطر بيظهر للدكتور "
             "جنب الخانة. الكتالوج الأصلي ما بيتغيّرش: خانة البرنامج بتستخبى ومش "
             "بتتمسح، وكود الخانة الجديدة ثابت ونوعها بيتحدد مرة واحدة، والاختيار "
             "اللي اتاخدت بيه قراءة ما يتشالش، و«رجّع الأصلي» بيرجّعه زي ما نزل.",
             "<b>Edit a specialty</b> (Specialty panels → «Edit» beside each): add "
             "a field by its type (number, choice from a list, yes/no, date, short "
             "text), hide one, rename it in Arabic and English, and move it up or "
             "down. For a number: its unit, the lowest and highest sensible value "
             "(a save refuses a number outside it and says so), decimal places, "
             "whether it is drawn as a curve, and whether it may carry an alert "
             "(the figure itself is set in «Specialty alert numbers»). «How it is "
             "measured» is a line the doctor sees beside the box. The original "
             "catalogue is never changed: a program field is hidden, not deleted; a "
             "new field's code is fixed and its type set once; an option a reading "
             "was taken with cannot be removed; and «Back to the original» puts it "
             "back as it came."),
            ("<b>أسرع في الإدخال:</b> الاختيارات أزرار بضغطة واحدة (وضغطة "
             "تانية تلغي)، والأرقام ١، ٢، ٣ بتختار، وEnter بينقلك للخانة اللي "
             "بعدها. جنب كل خانة إجابة الزيارة اللي فاتت بتاريخها، و«زي آخر "
             "مرة» بتنقل الاختيار بس — الأرقام عمرها ما بتتنقل، واللي بيتقرر كل "
             "جلسة ما لوش زرار. واللي اتنقل بيبان «منقول — راجعه». وجنب الرقم "
             "خط صغير بآخر قراءاته، وأول ما تكتب رقم النهارده بيظهر الفرق عن آخر "
             "مرة («↓ −3 % عن آخر مرة») — بلون واحد، والحكم عليه ليك. والأعراض "
             "(زي «أعراض من آخر زيارة» في القلب) أزرار بأيقونات: ضغطة = نعم، "
             "التانية = لأ، و«مفيش جديد» بتعلّم الباقي لأ؛ اللي ما تلمسوش ما "
             "بيتسجلش. والقايمة بتنطوي في سطر بيقول اللي اتسجل، وبتفضل مقفولة "
             "لو قفلتها. وبعض "
             "الخانات بتظهر بس لما تلزم (سبب التخدير الكلي مع التخدير الكلي). "
             "و<b>قوالبك</b>: املا اللوح زي الكشف الروتيني ودوس «احفظ اللوح كقالب»، "
             "والمرة الجاية ضغطة على اسمه تملا الخانات الفاضية؛ وتتشارك مع "
             "أطباء التخصص أو تتعدل من «قوالب لوح التخصص».",
             "<b>Faster entry:</b> answers are one-tap buttons (a second tap "
             "clears), the number keys 1, 2, 3 pick, and Enter moves to the next "
             "box. Beside each box is the last visit's answer and its date; «Same "
             "as last time» copies a choice only — numbers are never copied, and "
             "what is decided each session has no button. What was copied shows "
             "«Copied — check it». Beside a number is a small line of its last "
             "readings, and as you type today's the difference from last time "
             "appears («↓ −3 % from last time») — in one colour; the judgement is "
             "yours. Symptoms (such as «Symptoms since the last visit» in "
             "cardiology) are picture buttons: one tap = yes, a second = no, and "
             "«Nothing new» marks the rest no; what you don't touch isn't "
             "recorded. The list folds to one line saying what was recorded, and "
             "stays folded if you fold it. Some boxes appear only when they apply (the "
             "reason for general anaesthesia, with general anaesthesia). And "
             "<b>your templates</b>: fill the panel as a routine visit goes and "
             "press «Save the panel as a template»; next time one press on its "
             "name fills the empty boxes; share or edit them under «Specialty "
             "panel templates»."),
            ("<b>لوح القلب (مراجعة ٢٨ نوفمبر):</b> «حالة الطفل النهارده» و«مقارنة بآخر زيارة» "
             "و«الإيكو مقارنة بالسابق» بتتقرر كل زيارة؛ و«مرحلة العلاج» و«حالة العيب» "
             "و«محتاج وقاية من التهاب الشغاف» بتفضل وليها «زي آخر مرة». جنب التشبّع قبل/بعد "
             "القناة «القراءة جاية منين» (اتقاس هنا / من تقرير مستشفى الولادة بتاريخه / "
             "ما اتعملش). «التشبّع المستهدف للطفل ده» بيكتبه الطبيب، وتنبيه «التشبّع تحت الرقم» "
             "بيقارن بيه. مساحة سطح الجسم بتظهر تحت اللوح من وزن وطول التمريض بمعادلة "
             "Mosteller أو Haycock اللي الطبيب يختارها (ومن غير اختيار بالاتنين). وتنبيه INR "
             "بيتظبط بمدى (أقل وأعلى) من «تنبيهات التخصصات»، وطبيب الأسنان بيتنبّه لو طبيب "
             "القلب كتب «محتاج وقاية: نعم». وفيه كمان الفحص (النفخة، الكبد، الامتلاء الشعيري، "
             "النبض)، و«قرار التدخل» بأولويته وميعاده المستهدف — ولو الميعاد عدّى ومفيش «تاريخ "
             "التدخل اللي اتعمل» بيظهر «فات ميعاده» — وبعد التدخل الأيام من بعده بتظهر تحت اللوح "
             "مع الأجهزة اللي العمليات سجّلتها للطفل، و«جهاز مزروع» ونوبات الخفقان.",
             "<b>The cardiology panel (review of 28 Nov):</b> «The child today», «Compared "
             "with the last visit» and «Echo compared with the previous» are decided each "
             "visit; «Stage of care», «The defect» and «Needs endocarditis prophylaxis» last "
             "and offer «same as last time». Beside the pre/post-ductal saturation, «where "
             "the reading came from» (measured here / the birth hospital's report with its "
             "date / not done). «This child's target saturation» is the doctor's, and the "
             "«saturation below» alert compares with it. Body surface area shows under the "
             "panel from the nurse's weight and height, by the Mosteller or Haycock formula "
             "the doctor chooses (both when none is chosen). The INR alert takes a range (low "
             "and high) under «Specialty alerts», and the dentist is told when the "
             "cardiologist wrote «needs prophylaxis: yes». There is also the "
             "examination (murmur, liver, capillary refill, pulses), «Intervention "
             "decided» with its priority and target date — past it, with no «date the "
             "intervention was done», it reads «overdue» — and afterwards the days since "
             "show under the panel with the devices theatre recorded in this child, "
             "«Implanted device» and palpitation episodes."),
            ("<b>لوح الغدد والسكر (مراجعة ٢٩ نوفمبر):</b> تحت اللوح بتظهر <b>سرعة النمو</b> "
             "(سم في السنة من آخر طولين، والمدة بينهم مكتوبة لأن المدة القصيرة بتكبّر غلط "
             "القياس)، و<b>الطول المتوقع من الأبوين</b> بمعادلة Tanner من خانتي «طول الأب» "
             "و«طول الأم» (بيتكتبوا مرة)، و<b>الأنسولين لكل كجم</b> من «إجمالي وحدات الأنسولين في "
             "اليوم» ÷ وزن التمريض النهارده. محسوبين ومش بيتحفظوا، ومن غير حكم.",
             "<b>The endocrinology panel (review of 29 Nov):</b> under the panel show "
             "<b>growth velocity</b> (cm a year from the last two heights, with the time "
             "between them, since a short interval magnifies measuring error), the "
             "<b>mid-parental target height</b> by Tanner's formula from «Father's height» "
             "and «Mother's height» (written once), and <b>insulin per kilogram</b> from "
             "«Total insulin units a day» ÷ today's nurse weight. Computed, not stored, "
             "and no verdict."),
            ("<b>ضغط الدم بجداول AAP 2017:</b> تنبيه «ضغط الدم فوق الشريحة ٩٥» في لوح الغدد "
             "بيقارن آخر ضغط اتسجل بجدولي AAP 2017 الأصليين (٤ للأولاد و٥ للبنات) بسن الطفل "
             "وجنسه وطوله — الانقباضي والانبساطي كل واحد لوحده، والطول بأقرب عمود في الجدول. "
             "من ١٣ سنة بالحدود الثابتة (جدول ٣)، وأقل من سنة برّه الجداول. بينبّه في المرحلة ١ "
             "أو ٢ ويكتب جنبه إن قياس واحد مش تشخيص.",
             "<b>Blood pressure by the AAP 2017 tables:</b> the endocrinology alert «blood "
             "pressure above the 95th centile» compares the latest pressure with the "
             "guideline's own Tables 4 (boys) and 5 (girls) for the child's age, sex and "
             "height — systolic and diastolic each on its own, the height by the nearest "
             "column. From 13 years the fixed values (Table 3); under one year, outside the "
             "tables. It alerts at stage 1 or 2 and says beside it that one reading is not a "
             "diagnosis."),
            ("<b>لوح الصدر والحساسية (مراجعة ٣٠ نوفمبر):</b> تنبيه <b>«دورات كورتيزون بالفم»</b> "
             "بيعدّ من الروشتات كل يوم اتكتب فيه كورتيزون جهازي (ATC H02AB) بالفم — الكريم "
             "والبخاخة والحقنة مش دورة — وتنبيه <b>«دخل الطوارئ بسبب الصدر»</b> بيعدّ زيارات "
             "الطوارئ اللي تشخيصها في فصل الجهاز التنفسي (J00–J99). الاتنين محتاجين رقمين من "
             "شاشة أرقام العيادة: أكتر من كام مرة، وفي آخر كام شهر. وتحت اللوح بيظهر <b>PEF "
             "النهارده كنسبة من «أحسن PEF شخصي»</b> اللي الطبيب كتبه، ولما c-ACT أو ACT تتملي "
             "درجتها بتتكتب لوحدها في «درجة السيطرة». و<b>أسئلة GINA الأربعة</b> أداة بترخيص "
             "زي c-ACT: بتظهر بعد ما العيادة تدخل النص الرسمي وصاحب الإذن.",
             "<b>The respiratory and allergy panel (review of 30 Nov):</b> the alert "
             "<b>«oral corticosteroid courses»</b> counts, from prescriptions, each day a "
             "systemic corticosteroid (ATC H02AB) was written by mouth — a cream, an inhaler "
             "or an injection is not a course — and <b>«came to emergency for the chest»</b> "
             "counts emergency visits with a respiratory diagnosis (J00–J99). Both need two "
             "numbers from the clinic's numbers screen: more than how many, over how many "
             "months. Under the panel, <b>today's PEF as a share of the «personal best PEF»</b> "
             "the doctor wrote, and a finished c-ACT or ACT writes its total into «control "
             "score» by itself. The <b>four GINA questions</b> are a licensed tool like c-ACT: "
             "they appear once the clinic enters the official wording and who gave permission."),
            ("<b>PUCAI وwPCDAI (لوح الهضمي، ٩ ديسمبر):</b> مع لوح الجهاز الهضمي بيظهر في «أدوات التقييم» مقياسين، "
             "كل واحد لوحده: <b>PUCAI</b> للقولون التقرحي (٦ بنود، ٠–٨٥؛ Turner 2007) و<b>wPCDAI</b> لكرون (٨ بنود، "
             "٠–١٢٥؛ Turner 2012 — مش PCDAI العادي ولا نسخة مختصرة). اختار إجابة كل بند، والبرنامج بيجمع وبيكتب "
             "الفئة المنشورة جنب الدرجة: PUCAI أقل من ١٠ هدوء، ١٠–٣٤ خفيف، ٣٥–٦٤ متوسط، ٦٥ أو أكتر شديد؛ wPCDAI "
             "أقل من ١٢٫٥ هدوء، لحد ٤٠ خفيف، لحد ٥٧٫٥ متوسط، وأكتر شديد. سرعة الترسيب والألبومين في wPCDAI بتختارهم "
             "من التحليل. بند ناقص = مفيش درجة، والمرجع مكتوب تحت كل مقياس. <b>حدود العيادة (١٠ ديسمبر):</b> من "
             "«الإعدادات» ← «حدود فئات أدوات التقييم» المدير يقدر يحرّك الحد الأعلى لكل فئة (مش اسمها ولا النقط)، "
             "والحد المنشور مكتوب جنبه وزرار «رجّع للمنشور». التغيير بيتسجّل في سجل النشاط، وفي الكشف بيظهر "
             "«حدود العيادة» جنب الفئة.",
             "<b>PUCAI and wPCDAI (digestive panel, 9 Dec):</b> with the digestive panel, «Assessment tools» "
             "offers two scales, each on its own: <b>PUCAI</b> for ulcerative colitis (6 items, 0–85; Turner "
             "2007) and <b>wPCDAI</b> for Crohn's disease (8 items, 0–125; Turner 2012 — not the PCDAI and not "
             "a short version). Pick each item's answer; the program adds them up and writes the published "
             "band beside the score: PUCAI below 10 remission, 10–34 mild, 35–64 moderate, 65 or more severe; "
             "wPCDAI below 12.5 remission, up to 40 mild, up to 57.5 moderate, above that severe. ESR and "
             "albumin in the wPCDAI are picked from the lab result. A missing item means no score, and the "
             "source is written under each scale. <b>Clinic limits (10 Dec):</b> from «Settings» → «Assessment "
             "tool band limits» a manager may move each band's upper limit (not its name or the points), with the "
             "published limit beside it and «Back to the published». The change goes into the activity log, and "
             "the visit shows «Clinic limits» beside the band."),
            ("<b>EASI بيتحسب (لوح الجلدية، ٢ ديسمبر):</b> تحت خانة «شدّة الأكزيما EASI» افتح «احسب EASI من "
             "أجزائه»: لكل منطقة من الأربعة (الرأس والرقبة، الجذع، الذراعين، الرجلين) اكتب نسبة الإصابة والأربع "
             "علامات من ٠ لـ ٣. البرنامج بيحوّل النسبة لدرجة مساحة وبيضرب في مُعامل المنطقة — مُعاملات الأطفال لأقل "
             "من ٨ سنين من تاريخ الميلاد — وبيجمع (٠–٧٢)، وجنبه وصف الشدّة المنشور. من غير تاريخ ميلاد مفيش حساب. "
             "الأجزاء بتتحفظ جنب النتيجة، ونص ورقة ما بيتحسبش.",
             "<b>EASI worked out (dermatology panel, 2 Dec):</b> under «Eczema severity (EASI)» open «Work "
             "out EASI from its parts»: for each of the four regions (head and neck, trunk, upper limbs, "
             "lower limbs) write the share involved and the four signs 0 to 3. The program turns the "
             "share into an area score, multiplies by the region's multiplier — the children's under "
             "8 years, from the birth date — and adds them up (0–72), with the published severity word "
             "beside it. No birth date, no score. The parts are kept beside the result; half a sheet is "
             "not a score."),
            ("<b>SCORAD بيتحسب:</b> تحت خانة «شدّة الأكزيما SCORAD» افتح «احسب SCORAD من أجزائه» "
             "واكتب المساحة المصابة (A)، والعلامات الستة من ٠ لـ ٣ (B)، والحكة وقلة النوم من ٠ لـ ١٠ (C). "
             "الرقم بيتكتب في الخانة لوحده بالمعادلة المنشورة A/5 + 7B/2 + C، والسيرفر بيحسبه تاني "
             "وهو بيحفظ، والأجزاء بتتحفظ جنبه. الحسبة الناقصة مش درجة: الخانة بتفضل باللي الطبيب كتبه.",
             "<b>SCORAD worked out:</b> under «Eczema severity (SCORAD)» open «Work out SCORAD "
             "from its parts» and enter the extent (A), the six signs 0–3 (B), and itch and "
             "sleeplessness 0–10 (C). The box fills itself by the published formula A/5 + 7B/2 "
             "+ C, the server works it out again on save, and the parts are kept beside it. Half "
             "a calculation is not a score: the box keeps what the doctor typed."),
            ("<b>لوح المخ والأعصاب (مراجعة ٣٠ نوفمبر):</b> «تاريخ آخر نوبة» بيتكتب مرة، وتحته عدد "
             "الأيام من غير نوبات لحد يوم الكشف بيتحسب لوحده (خانة «أطول فترة بلا نوبة» اتقفلت "
             "وقرايتها القديمة فاضلة باسمها). نوع النوبة وأطول نوبة بيظهروا بس لما عدد النوبات في "
             "الشهر أكتر من صفر. «محطات التطور» بقت نفس الأربع خانات بتاعة لوح التطور، فقراية واحدة "
             "بتجاوب اللوحين، ولو الطبيب شغال بالاتنين بتظهر مرة واحدة. وتنبيه <b>«الجرعة لكل كجم "
             "قلّت بزيادة الوزن»</b> بيقارن وزن يوم روشتة أدوية الصرع الأخيرة بوزن النهارده ويقول "
             "النسبة ومجم/كجم قبل وبعد — من غير ما يقترح جرعة — لما تعدّي النسبة اللي العيادة كتبتها.",
             "<b>The neurology panel (review of 30 Nov):</b> «Date of the last seizure» is "
             "written once, and under it the seizure-free days up to the visit are worked out "
             "(the «longest seizure-free period» box is retired, its old readings keeping their "
             "name). Seizure type and longest seizure show only when the month had seizures. "
             "«Developmental milestones» are now the developmental panel's own four boxes, so one "
             "reading answers both panels, and a doctor working both is asked once. The alert "
             "<b>«dose per kg fell as the weight rose»</b> compares the weight on the day the "
             "last antiepileptic prescription was written with today's, and says the percentage "
             "and the mg/kg before and after — suggesting no dose — once it passes the clinic's "
             "percentage."),
            ("<b>لوح التطور والسلوك (مراجعة ٣٠ نوفمبر):</b> <b>النوم</b> — نوع المشكلة، ومرات الصحيان "
             "بالليل، والشاشة قبل النوم، والروتين؛ و«شخير أو توقف تنفس» بيطلع تنبيه إنه محتاج تقييم. "
             "<b>الدواء</b> — الاستجابة كل زيارة، والآثار الجانبية كعلامات (الشهية، الأرق، الصداع أو "
             "ألم البطن، المزاج، التيكات)، والنبض والضغط بيتقروا من العلامات الحيوية. تنبيه «الوزن هبط "
             "بعد بدء المنشّط» بيرن بس للطفل اللي عليه منشّط في الروشتات وبعد أول روشتة منه. "
             "<b>فقدان مهارة</b> بيرن لوحده لما أي محطة تتعلّم «تراجع» (في لوح التطور والأعصاب). "
             "و<b>M-CHAT وVanderbilt فحص أولي مش تشخيص</b>: الخانة عليها العلامة دي، ولما المختص يحط "
             "درجات الاستبيان في التقييم بتتكتب في خانات اللوح — من غير ما يتضاف أي تشخيص أو مشكلة.",
             "<b>The development and behaviour panel (review of 30 Nov):</b> <b>sleep</b> — the kind "
             "of problem, night wakings, a screen before bed and a routine; «snoring or stopped "
             "breathing» raises an alert that it needs an assessment. <b>The medicine</b> — the "
             "response each visit, side effects as chips (appetite, insomnia, headache or tummy "
             "ache, mood, tics), and the pulse and pressure read from the vitals. «Weight fell after "
             "starting the stimulant» rings only for a child with a stimulant in the prescriptions, "
             "and only after the first one. <b>A lost skill</b> rings by itself when any milestone "
             "is marked «regressed» (developmental and neurology panels). And <b>M-CHAT and "
             "Vanderbilt are screening, not diagnosis</b>: the boxes say so, and when the specialist "
             "puts a questionnaire's scores into the assessment they are written into the panel "
             "boxes — adding no diagnosis and no problem."),
            ("<b>لوح الجهاز الهضمي (مراجعة ١ ديسمبر):</b> تحت «محيط منتصف الذراع» بيظهر Z على منحنى "
             "WHO لمحيط الذراع حسب السن والجنس (من ٣ لـ٦٠ شهر، من جداول WHO المنشورة)، وبعد ±٣ بيتقال "
             "«أكتر من» من غير رقم. وتنبيه <b>«TTG ما نزلش رغم الحمية»</b> بيقارن آخر نتيجتين لأجسام "
             "السيلياك من المعمل: بيرن لو نزلت بأقل من أو يساوي الرقم اللي العيادة كتبته، وبس للطفل اللي "
             "آخر حاجة مكتوبة عنه «ملتزم» بالحمية.",
             "<b>The digestive panel (review of 1 Dec):</b> under «Mid-upper arm circumference» "
             "its Z on the WHO arm circumference-for-age curve shows by age and sex (3 to 60 "
             "months, from WHO's published tables); beyond ±3 it says «beyond» without a number. "
             "The alert <b>«TTG not falling despite the diet»</b> compares the lab's last two "
             "coeliac antibody results: it rings when they fell by no more than the clinic's "
             "number, and only for a child last recorded as keeping to the diet."),
            ("<b>لوح أمراض الدم (مراجعة ١ ديسمبر):</b> «تاريخ آخر نقل دم» بيتكتب في اللوح، ولو المستشفى "
             "سجّل نقل في سجل النقل الأحدث منهم هو المحسوب. تنبيه <b>«تأخّر عن موعد النقل»</b> بيرن لما "
             "آخر نقل + «الفاصل بين النقلتين» يعدّي من غير نقل. تحت اللوح <b>مزيل الحديد لكل كجم</b> من "
             "آخر روشتة ووزن (الرقم بس). وتنبيه <b>أدوية G6PD</b> بقايمة العيادة نفسها — من «أرقام "
             "التنبيهات» ← «قايمة أدوية G6PD»: ضيف المادة الفعالة، والتنبيه بيرن لو اتكتبت لطفل مكتوب "
             "عنده نقص G6PD. البرنامج مش بيجيب قايمة من عنده.",
             "<b>The blood panel (review of 1 Dec):</b> «Date of the last transfusion» is written "
             "on the panel, and if the hospital logged one, the later of the two counts. "
             "<b>«Late for the transfusion»</b> rings when the last transfusion plus «interval "
             "between transfusions» has passed with none since. Under the panel, <b>the iron "
             "chelator per kg</b> from the latest prescription and weight (the number only). "
             "And the <b>G6PD medicines</b> alert uses the clinic's own list — «Alert numbers» → "
             "«G6PD medicine list»: add the active ingredient, and the alert rings when it is "
             "written for a child with G6PD deficiency on file. The program ships no list."),
            ("<b>تقييم خطر التسوّس (AAPD):</b> في لوح الأسنان تحت خانة «خطر التسوّس» افتح النموذج — "
             "جدول AAPD لسن الطفل يوم الكشف (من صفر لـ٥ سنين أو ٦ وأكتر). علّم العوامل اللي تنطبق، "
             "والبرنامج بيعدّ «أه» في كل عمود (عالي، متوسط، منخفض). المستوى اختيارك أنت: النموذج نفسه "
             "بيقول إن المستوى بيتحدد بغلبة العوامل والرأي الإكلينيكي، من غير معادلة.",
             "<b>Caries-risk assessment (AAPD):</b> on the dentistry panel, under «Caries risk», "
             "open the form — the AAPD table for the child's age on the day (0-5 years or ≥6). "
             "Tick the factors that apply and the program counts the «Yes» in each column (high, "
             "moderate, low). The level is your choice: the form itself says it is set by the "
             "preponderance of factors and clinical judgment, with no formula."),
            ("<b>لوح الكلى والمسالك (مراجعة ١ ديسمبر):</b> eGFR بتاع المعمل ظاهر تحت اللوح بآخر نتيجة "
             "ومنحناها (والمعمل بيحسب Schwartz بجنب السرير لو مفعّله). تنبيه <b>«eGFR يهبط عبر "
             "الزيارات»</b> بيقارن آخر نتيجتين بالرقم اللي العيادة كتبته. <b>كمية البول مل/كجم/ساعة</b> "
             "بتتحسب لوحدها من «كمية البول المجمّعة» و«مدة التجميع» ووزن النهارده، ولو اتكتبت بإيد من "
             "غيرهم بتفضل زي ما هي. وتنبيه الضغط بقى بجداول AAP 2017 بنفس قواعد لوح الغدد.",
             "<b>The kidney panel (review of 1 Dec):</b> the laboratory's eGFR shows under the panel "
             "with the newest result and its curve (the lab works out the bedside Schwartz when it "
             "is set to). The alert <b>«eGFR falling across visits»</b> compares the last two "
             "results with the clinic's number. <b>Urine ml/kg/h</b> is worked out from «urine "
             "collected», «collection time» and today's weight; typed by hand without them, it "
             "stays as typed. The blood-pressure alert now uses the AAP 2017 tables with the "
             "endocrinology rules."),
            ("<b>لوح حديثي الولادة والخُدَّج (مراجعة ٢ ديسمبر):</b> تحت اللوح بتظهر الأعمار — العمر الزمني، "
             "وعمر الحمل عند الولادة من ملف الطفل، والعمر بعد آخر دورة (PMA)، والعمر المصحّح للي اتولد قبل ٣٧ "
             "أسبوع ولحد إمتى المنحنيات بتتقري بيه — ومعاها حدود منحنى Fenton (لحد ٥٠ أسبوع بعد آخر دورة، "
             "وبعدها منحنيات WHO بالعمر المصحّح). <b>زيادة الوزن جم/كجم/يوم</b> بالمعادلة الأُسّية بس (Patel 2005) "
             "من آخر وزن قبل الزيارة ووزن النهارده، والوزنين والمدة مكتوبين جنبها. و<b>الرضاعة مل/كجم/يوم</b> بتتحسب "
             "لوحدها من «إجمالي الحليب في ٢٤ ساعة» ووزن الزيارة؛ لو اتكتبت بإيد من غيره بتفضل زي ما هي.",
             "<b>The newborn and preterm panel (review of 2 Dec):</b> under the panel, the ages — "
             "chronological, gestation at birth from the child's file, postmenstrual age, and the "
             "corrected age for a child born before 37 weeks with how long the charts use it — with "
             "where the Fenton chart ends (50 weeks postmenstrual; WHO charts at the corrected age "
             "after that). <b>Weight gain in g/kg/day</b> by the exponential model only (Patel 2005), "
             "from the last weight before the visit and today's, with both weights and the interval "
             "beside it. <b>Feeding in ml/kg/day</b> is worked out from «total milk in 24 hours» and "
             "the visit's weight; typed by hand without the total, it stays as typed."),
            ("<b>العمليات واليوم بعد العملية (مراجعة الجراحة، ١٠ ديسمبر):</b> من ملف الطفل ← «العمليات» "
             "(أو من لوح الجراحة في الزيارة) تسجّل كل عمليات الطفل: التاريخ والاسم والنوع (بكلام العيادة) "
             "والمستشفى أو الجرّاح. لوح الجراحة بيعرض كل عملية واليوم بعدها على تاريخ الزيارة، وخانة "
             "«اليوم بعد العملية» بتتملي لوحدها وقت الحفظ من آخر عملية قبل الزيارة. يوم العملية = اليوم "
             "صفر (POD 0): عملية ١ ديسمبر وزيارة ٥ ديسمبر = POD 4. الرقم اللي الطبيب كتبه بإيده (مثلاً "
             "عملية برّه لسه ما اتسجلتش) بيفضل زي ما هو. العمليات اللي خلصت في غرفة عمليات المستشفى بتظهر جنبهم من غير ما "
             "تتنسخ، والعملية اللي لسه مكانها «العملية المخطط لها».",
             "<b>Operations and the post-operative day (surgery review, 10 Dec):</b> from the child's "
             "file → «Operations» (or from the surgery panel in the visit) record every operation: the "
             "date, the name, the type (in the clinic's words) and the hospital or surgeon. The surgery "
             "panel shows each with its post-operative day on the visit's date, and the «Post-operative "
             "day» box fills itself on save from the latest operation before the visit. The day of the "
             "operation is day 0 (POD 0): operated on 1 December, seen on 5 December = POD 4. A figure the "
             "doctor typed (an operation elsewhere, not recorded yet) stays. Cases finished in this hospital's own "
             "theatre show beside them without being copied, and one not done yet goes in «Planned "
             "procedure»."),
            ("<b>مسح حديثي الولادة وخطة الطوارئ (مراجعة الوراثة والأيض، ١٠ ديسمبر):</b> «مسح حديثي الولادة» سجل واحد "
             "للطفل، مش خانة في الزيارة: بيظهر كامل جنب لوح الوراثة، وملخّص بباب جنب لوح حديثي الولادة، ويتعدّل من "
             "«مسح حديثي الولادة وخطة الطوارئ» في ملف الطفل. الحالات سبعة: ما اتعملش، مش معروف، العينة اتاخدت والنتيجة "
             "لسه، طبيعي، غير طبيعي، مطلوب إعادة، الأهل رفضوا. <b>«مش معروف» غير «ما اتعملش»</b>، ومفيش سجل خالص بيتقري "
             "«مش معروف». كل حالة ليها تنبيهها: «ما اتعملش» محتاج يتعمل، «مش معروف» اتأكد وهات النتيجة، «النتيجة لسه» "
             "تابعها، «غير طبيعي» متابعة عاجلة، «إعادة» هات العينة التانية؛ و«الأهل رفضوا» من غير تنبيه. "
             "<b>خطة الطوارئ</b> بتيجي من المركز: ملف مرفوع، أو اسم الطبيب اللي أصدرها، ومعاها المرض ودرجة الخطورة والمركز "
             "والتليفون وتاريخ الإصدار وآخر تحديث؛ بتظهر في أول ملف الطفل وليها ورقة للطباعة. تنبيه «مفيش خطة طوارئ» بيرن "
             "لطفل ملفه فيه حالة أيضية من حالات اللوح، أو كود ICD من E70–E72 أو E74، أو حمية علاجية، أو نوبة أيض. "
             "<b>البرنامج ما بيكتبش خطة من اسم التشخيص.</b>",
             "<b>Newborn screen and emergency plan (genetics and metabolic review, 10 Dec):</b> the newborn "
             "screen is one record per child, not a box in the visit: in full beside the genetics panel, as a "
             "summary with a door beside the newborn panel, edited from «Newborn screen and emergency plan» on "
             "the child's file. Seven states: not done, unknown, pending, normal, abnormal, repeat required, "
             "declined. <b>«Unknown» is not «not done»</b>, and no record at all reads as «unknown». Each state "
             "has its own alert: not done — have it done; unknown — check and get the result; pending — follow "
             "the result; abnormal — urgent follow-up; repeat — get the new sample; declined raises none. The "
             "<b>emergency plan</b> comes from the centre: an uploaded file, or the name of the specialist who "
             "issued it, with the condition, severity, centre, phone, issue date and last update; it shows at "
             "the top of the child's file and has a page to print. «No emergency plan» fires for a child whose "
             "file holds one of the panel's metabolic conditions, an ICD code in E70–E72 or E74, a therapeutic "
             "diet or a metabolic crisis. <b>The program never writes a plan from the diagnosis's name.</b>"),
            ("<b>لوح الأنف والأذن (مراجعة ٨ ديسمبر):</b> الرسم الطبلي بقى لكل أذن خانة، والقراءات القديمة بتظهر تحت "
             "«قراءات قديمة من غير جهة» والطبيب بينقل كل واحدة لأذنها. تنبيه <b>«الرسم الطبلي B مستمر»</b>: العيادة بتكتب "
             "أقل مدة بالشهور، وبيرن لو أذن آخر قراءاتها المتتالية B ومدتها المدة دي أو أكتر («لم يُعمل» مش قراءة). "
             "و<b>استبيان نوم الأطفال (PSQ)</b> أداة بترخيص: بعد ما العيادة تدخل نص الأسئلة الرسمي في «الأدوات المرخّصة»، "
             "الدرجة = عدد «أيوه» ÷ الأسئلة اللي اتجاوبت («مش عارف» ما بتتحسبش)، و٠٫٣٣ فأكتر عند حد الفحص، وبتتكتب في "
             "خانة «درجة استبيان النوم PSQ».",
             "<b>The ENT panel (review of 8 Dec):</b> the tympanogram now has a box for each ear; old readings "
             "show under «Old readings with no side» and the doctor moves each to its ear. The <b>«tympanogram "
             "B persists»</b> alert: the clinic writes the least period in months, and it fires when an ear's "
             "latest readings in a row are B over at least that long («not done» is not a reading). The "
             "<b>Pediatric Sleep Questionnaire (PSQ)</b> is a licensed tool: once the clinic enters the official "
             "wording in «Licensed tools», the score is the «yes» answers ÷ the questions answered («don't know» "
             "not counted), 0.33 or more is at the screening cut-off, and it fills «PSQ score»."),
            ("<b>لوح الأمراض المعدية (مراجعة ٩ ديسمبر):</b> اكتب <b>«تاريخ بداية الحمى»</b> و«عدد أيام الحمى» "
             "بيتحسب لوحده، ويوم البداية نفسه هو اليوم الأول (زي عدّ حمى كاواساكي)؛ من غير التاريخ الرقم بيفضل زي ما "
             "اتكتب بإيد. وتنبيه <b>«مخالطة درن ومفيش فحص»</b> بقى شغال من غير رقم: بيرن لو آخر «مخالطة حالة معروفة» "
             "مكتوب فيها «درن» ومفيش طلب «اختبار التيوبركلين (مانتو)» ولا «IGRA» من يوم ما المخالطة اتكتبت؛ أي طلب "
             "بيسكّته، حتى لو النتيجة لسه ما جاتش.",
             "<b>The infectious diseases panel (review of 9 Dec):</b> write <b>«Fever started on»</b> and «Days "
             "of fever» is worked out, the first day counting as day 1 (the way Kawasaki fever is counted); "
             "without the date the figure stays as typed. The <b>«TB contact, no test»</b> alert now works with no "
             "number: it fires when the newest «Contact with a known case» says TB and no tuberculin skin test "
             "(Mantoux) or IGRA was asked for since the contact was written down; any request stops it, even "
             "before its result comes back."),
            ("<b>تنبيه «كورتيزون موضعي قوي لفترة طويلة» (لوح الجلدية، ٩ ديسمبر):</b> العيادة بتختار الأدوية — في "
             "<b>دليل الأدوية</b> افتح «تعديل» الدوا وعلّم «كورتيزون موضعي قوي (لتنبيه الجلدية)» — وبتكتب المدة "
             "بالأسابيع في شاشة التنبيهات. البرنامج مش بيقرر قوة أي كورتيزون. بيرن لما دوا متعلّم يتكتب زيارة ورا "
             "زيارة من أول مرة لآخر مرة المدة دي أو أكتر، وبيقول اتكتب في كام زيارة ومن إمتى لإمتى. زيارة كتبت "
             "أدوية تانية من غيره بتقطع العدّ، وخانة «المدة» في الروشتة مش بتتقري.",
             "<b>The «potent topical steroid for a long time» alert (dermatology panel, 9 Dec):</b> the clinic "
             "chooses the medicines — in the <b>drug guide</b> open the drug's «Edit» and tick «Potent topical "
             "steroid (for the dermatology alert)» — and writes the period in weeks on the alerts screen. The "
             "program does not decide any steroid's potency. It fires when a marked medicine was written visit "
             "after visit for that long or longer, first to last, and says on how many visits and from when to "
             "when. A visit that wrote other medicines without it ends the count; the prescription's «duration» "
             "text is not read."),
            ("<b>القياسات عبر الزيارات (لوح العيون، ٩ ديسمبر):</b> لما الطفل يتقاس في زيارتين أو أكتر، تحت اللوح بيظهر "
             "لكل عين: الحدة اتحسنت أو قلّت كام سطر؛ والمكافئ الكروي من كام لكام، والتغيّر في كام يوم ومعدله في السنة "
             "واتجاهه (ناحية السالب أو الموجب)؛ وطول المحور ومعدله في السنة. ومعاه جدول بكل الزيارات. البرنامج ما "
             "بيقولش «أحسن» أو «أوحش» على المقاس — ده حسب حالة الطفل وقرار الطبيب — و«زي ما هي» بس لو الرقم ما اتحركش.",
             "<b>The measurements over the visits (eye panel, 9 Dec):</b> once a child has been measured on two "
             "visits or more, under the panel for each eye: acuity better or worse by how many lines; the "
             "spherical equivalent from and to, the change over how many days, its rate a year and its "
             "direction (towards minus or plus); and axial length with its rate a year — with a table of "
             "every visit. The program does not call a refraction change «better» or «worse» — that depends "
             "on the child and is the doctor's — and says «unchanged» only when the figure did not move."),
            ("<b>لوح العظام (مراجعة ٩ ديسمبر):</b> اكتب <b>زاوية كوب لكل انحناء</b> — الصدري العلوي (PT) "
             "والصدري الرئيسي (MT) والصدري القطني/القطني (TL/L) — و«أكبر انحناء» بيتحسب منهم لوحده؛ لو انحناء واحد "
             "بس اكتبه في خانته أو في «أكبر انحناء». تنبيه «زاوية الجنف زادت» بيقرا كل انحناء وبيقول أنهي واحد اتحرك "
             "ومن كام لكام. و<b>فرق طول الساقين</b> بيتحسب من طول كل ساق والأقصر مكتوبة جنبه؛ لو اتقاس بطريقة تانية "
             "(البلوكات) اكتبه بإيدك وسيب الخانتين فاضيين.",
             "<b>The orthopaedics panel (review of 9 Dec):</b> write <b>a Cobb angle for each curve</b> — proximal "
             "thoracic (PT), main thoracic (MT) and thoracolumbar/lumbar (TL/L) — and «largest curve» is worked "
             "out from them; with one curve only, type it in its box or in «largest curve». The «Cobb angle rose» "
             "alert reads every curve and says which one moved, from what to what. The <b>leg-length "
             "difference</b> is worked out from each leg's length, the shorter leg said beside it; measured "
             "another way (blocks), type it by hand and leave the two lengths empty."),
            ("<b>لوح الروماتيزم (مراجعة ٩ ديسمبر):</b> اكتب <b>تقييم الطبيب العام</b> و<b>تقييم الأهل/الطفل العام</b> "
             "(٠–١٠) و«سرعة الترسيب للـ JADAS» مع المفاصل النشطة، و<b>JADAS-10</b> بيتحسب لوحده وقت الحفظ (المفاصل لحد "
             "١٠، وسرعة الترسيب (س.ت − ٢٠) ÷ ١٠ بين ٠ و١٠)؛ ومن غير سرعة الترسيب بيتحسب <b>cJADAS-10</b>. جنب الرقم الحالة "
             "بحدود ACR 2021 لو نوع JIA قليل المفاصل أو متعدد المفاصل RF سلبي. و<b>جدول فحص العين</b> بتاع العيادة (الإعدادات "
             "← لوحات التخصص ← التنبيهات ← «جدول فحص العين لـ JIA»): كل سطر أنواع وANA وسن بداية ومدة وكل كام شهر، وأول سطر "
             "ينطبق على الطفل بيحدد ميعاد تنبيه «فحص العين فات ميعاده».",
             "<b>The rheumatology panel (review of 9 Dec):</b> write the <b>physician global</b> and the <b>parent/"
             "child global</b> (0–10) and «ESR for JADAS» with the active joints, and <b>JADAS-10</b> is worked out "
             "on saving (joints up to 10, the ESR as (ESR − 20) ÷ 10 between 0 and 10); without the ESR "
             "<b>cJADAS-10</b> is worked out. Beside it, the ACR 2021 state when the JIA category is "
             "oligoarthritis or RF-negative polyarthritis. The clinic's <b>eye-check table</b> (Settings → "
             "specialty panels → alerts → «JIA eye-check schedule»): each row categories, ANA, age at onset, "
             "years since onset and every how many months; the first row matching the child sets when «Eye "
             "check overdue» fires."),
            ("<b>متابعة القلب للفتحات (قرار ١٠ ديسمبر):</b> في لوح القلب اختار <b>«نوع الفتحة»</b> (ASD / VSD / PDA / AVSD) "
             "واكتب حجمها والأعراض. العيادة بتكتب <b>جدول متابعة القلب</b> (الإعدادات ← لوحات التخصص ← التنبيهات ← «جدول "
             "متابعة القلب»): كل سطر أنواع الفتحة، والحجم من/لحد بالمم، والأعراض في آخر مراجعة (أي حاجة / مفيش عَرَض «نعم» / "
             "فيه عَرَض «نعم»)، وكل كام شهر. البرنامج مفيهوش ولا فترة. أول سطر ينطبق بيحدد الميعاد من آخر مراجعة قلب، وكارت "
             "«متابعة القلب الجاية» تحت اللوح بيقول التاريخ وفاضل كام يوم أو فات من كام، ومنين جه. والطبيب يقدر يكتب "
             "«ميعاد متابعة القلب الجاي» للطفل فيكسب على الجدول. تنبيه «متابعة القلب فات ميعادها» بيرن لما الميعاد يعدّي. "
             "<b>النوع الفرعي و«معزولة / مركبة / مستبعدة»</b> في اللوح: السطر ممكن يكون لنوع فرعي، والحالة المركبة أو المستبعدة "
             "ما بتاخدش ميعاد من الجدول. <b>القواعد بإصدارات (١٩ ديسمبر):</b> الحفظ بيعمل مسودة إصدار جديد بمصدرها (إجباري)، "
             "وما بتقترحش حاجة لحد ما طبيب شغال على لوح القلب يعتمدها بعد ما يراجعها على المصدر؛ ومن أول اعتماد الإصدار المعتمد "
             "بس هو اللي بيقترح، والقديم ما بيتعدّلش. السطر ممكن يسأل عن حالة العيب (مش مُصلح / اتصلح / فيه متبقي). ولو سطر "
             "بيسأل عن حاجة مش مكتوبة في الملف، البرنامج بيقف وبيقول «ناقص: …» بدل ما يقترح. <b>الاقتراح وقرار الطبيب:</b> "
             "تحت الكارت زرار «موافق»، أو «غيّر الميعاد» بتاريخ وسبب إجباري (ولو المحرك وقف على معلومة ناقصة: «اكتب الميعاد» "
             "بسبب). كل قرار بيتحفظ بالاقتراح اللي كان قدامه (الإصدار والسطر والبيانات)، وعمره ما بيتمسح، وبيظهر في «قرارات "
             "متابعة القلب». القرار مربوط بمراجعة القلب اللي اتاخد عليها: مراجعة أحدث بتسأل تاني. وميعاد الطبيب المكتوب في "
             "اللوح بيفضل يكسب. <b>بعد الإصلاح:</b> السطر ممكن يسأل اتقفل إزاي (جراحة / قسطرة — من «حالة "
             "العيب»)، وبقاله كام شهر من الإصلاح (من «تاريخ التدخل اللي اتعمل» في اللوح، ومش بيتقري غير لما "
             "العيب يتعلّم إنه اتصلح)، والشهور تتحسب من آخر مراجعة أو من تاريخ الإصلاح نفسه. ولو السطر محتاج "
             "تاريخ الإصلاح ومش مكتوب، البرنامج بيقف ويقول «ناقص: تاريخ التدخل». <b>«قايمة أطفال الفتحات»</b> "
             "(من جدول متابعة القلب أو من الكارت): كل طفل مكتوب له فتحة، بالنوع والحالة والحجم وآخر مراجعة والميعاد "
             "الجاي (أو الناقص)، والمتأخر الأول — ومعاه آخر وزن والـ Z بتاعه جنب اللي قبله ولينك لمنحنى النمو. "
             "بتتفلتر بالفتحة والحالة والمتأخرين، وبتتطبع. <b>مسارات ACC 2026 (٢٢ ديسمبر):</b> سطر القواعد "
             "ممكن يقول سن الطفل من/لحد (بالشهور)، والفترة كمدى بالأسابيع أو الشهور أو السنين («كل ٣–٦ شهور»)، "
             "ونتايج بيكتبها الطبيب في اللوح (الشنت مؤثر، تمدد البطين الأيمن، تمدد الجانب الأيسر، شك في ضغط رئوي، "
             "وصف الـ PDA، العيب المتبقي، ارتجاع الصمام الأذيني البطيني الأيسر)، والفحوص (إيكو، رسم قلب، أشعة صدر: "
             "مطلوب أو لو محتاج)، وملاحظة، ومكان السطر في المصدر. والسطر ممكن ما يحطش ميعاد ويقول بداله «خروج من "
             "متابعة القلب» أو «يُنظر في التدخل» أو «تقييم إضافي». الكارت بيقترح أول المدى وبيعرض المدى كله؛ أي يوم "
             "جوه المدى الطبيب يختاره من غير سبب، وبرّه المدى السبب إجباري؛ والمتابعة ما بتتحسبش متأخرة غير لما "
             "المدى يخلص. ولو السطر سأل عن نتيجة مش مكتوبة، البرنامج بيقف ويقول إنها ناقصة. <b>«ابدأ مسودة من "
             "ACC 2026»</b> في جدول متابعة القلب بيحفظ السطور المنقولة من الأشكال ٢–١١ (وجنب كل سطر الشكل والصفحة) "
             "كمسودة إصدار جديد، وما بتقترحش حاجة لحد ما دكتور القلب يراجعها على الدليل ويعتمد. ولو الكارت قال إن "
             "نتيجة ناقصة (زي «تمدد البطين الأيمن»)، <b>إجاباتها بتظهر جوه الكارت نفسه</b>: دوسة واحدة بتسجّلها "
             "في لوح القلب وبتحفظ الزيارة كلها، والاقتراح بيظهر على طول. "
             "<b>التذكير بمتابعة القلب (٢٢ ديسمبر):</b> في جدول متابعة "
             "القلب كارت «التذكير بمتابعة القلب»، <b>مقفول</b> لحد ما طبيب شغال على لوح القلب يراجع المواعيد ويفتحه "
             "(المدير لوحده ما يقدرش يفتحه، بس يقدر يقفله)، وبيتكتب مين فتحه وإمتى. لما يتفتح: الطفل اللي ميعاده قرّب "
             "(قبله بالأيام اللي العيادة كتبتها، ١٤ لو ما اتكتبش) أو فات، ومالوش حجز جاي، بيظهر في «شغل النهارده» في "
             "الرسايل تحت «متابعة القلب»، والاستقبال يبعت «تذكير بمتابعة القلب» بضغطة (النص من قوالب الرسايل). نفس "
             "الأسرة ما بتتفكّرش تاني قبل ١٤ يوم، والرسالة اللي في الطابور بتتلغي لو الأسرة حجزت أو التذكير اتقفل. وفي "
             "«قايمة أطفال الفتحات» بيظهر تحت الميعاد: محجوز يوم كذا، أو اتبعت تذكير، أو زرار «ابعت تذكير». تنبيه «متابعة "
             "القلب فات ميعادها» في الزيارة مالوش دعوة بالمفتاح ده وشغّال زي ما هو.",
             "<b>Heart follow-up for septal defects and the duct (decision of 10 Dec):</b> on the heart panel choose "
             "<b>«Defect type»</b> (ASD / VSD / PDA / AVSD) and write its size and the symptoms. The clinic writes the "
             "<b>heart follow-up table</b> (Settings → specialty panels → alerts → «Heart follow-up table»): each row "
             "the defect types, size from/up to in mm, symptoms at the last review (any / no symptom marked yes / a "
             "symptom marked yes) and every how many months. The program ships no interval. The first matching row "
             "sets the date from the last heart review, and the «Next heart review» card under the panel gives the "
             "date, the days left or overdue, and where it came from. The doctor may write «Next heart review» for "
             "the child, which wins over the table. «Heart follow-up overdue» fires once the date has gone by. "
             "<b>Subtype and «isolated / complex / excluded»</b> on the panel: a row may be for a subtype, and a complex "
             "or excluded child gets no date from the table. <b>Versioned rules (19 Dec):</b> saving makes a draft of a "
             "new version with its source (required); it suggests nothing until a doctor working the heart panel "
             "approves it after checking it against the source. From the first approval on, only the approved version "
             "suggests, and old versions are never edited. A row may ask about the defect (unrepaired / repaired / "
             "residual). When a row asks about something the file does not hold, the program stops and says "
             "«Missing: …» instead of suggesting. <b>The suggestion and the doctor's answer:</b> under the card, "
             "«Accept», or «Change the date» with a date and a required reason (and when the engine stopped on a "
             "missing fact, «Set the date» with a reason). Each answer is kept with the suggestion it answered "
             "(version, row, facts), never deleted, under «Heart follow-up answers». An answer belongs to the heart "
             "review it was given on: a newer review asks again. The doctor's own date on the panel still wins. "
             "<b>After the repair:</b> a row may ask how it was closed (surgery / catheter — from «The defect»), how "
             "many months since the repair (from «Date the intervention was done» on the panel, read only once the "
             "defect is marked closed), and count its months from the last review or from the repair itself. A row "
             "that needs the repair's date when none is written stops with «Missing: the intervention's date». "
             "<b>«Children with septal defects»</b> (from the heart follow-up table or the card): every child with a "
             "defect, by type and state, size, last review and next date (or what is missing), the late ones first — "
             "with the last weight and its Z beside the one before, and a link to the growth chart. Filtered by "
             "defect, state and late; printable. <b>ACC 2026 pathways (22 Dec):</b> a rule row may give the child's "
             "age from/up to (months), the interval as a range in weeks, months or years («every 3–6 months»), "
             "findings the doctor writes on the panel (significant shunt, RV dilation, left heart dilation, concern "
             "for pulmonary vascular disease, the PDA's description, the residual lesion, left AV valve "
             "regurgitation), the tests (echo, ECG, chest X-ray: needed or if needed), a note and where in the "
             "source the row comes from. A row may give no date and say instead «discharge from heart follow-up», "
             "«consider intervention» or «further evaluation». The card suggests the start of the range and shows "
             "all of it; any day inside the range is the doctor's choice without a reason, outside it a reason is "
             "required; and the follow-up is late only once the range ends. A row asking for a finding that is not "
             "written stops the engine and says it is missing. <b>«Start a draft from ACC 2026»</b> on the heart "
             "follow-up table saves the rows transcribed from Figures 2–11 (each with its figure and page) as a "
             "draft of a new version; it suggests nothing until the cardiologist checks it against the guideline "
             "and approves. When the card says a finding is missing (such as «RV dilation»), <b>its answers are in "
             "the card itself</b>: one tap records it on the heart panel and saves the whole visit, and the "
             "suggestion appears. "
             "<b>The heart follow-up reminder (22 Dec):</b> on the heart "
             "follow-up table, the «Heart follow-up reminder» card is <b>off</b> until a doctor who works the heart "
             "panel reviews the dates and switches it on (the administrator alone cannot switch it on, only off); who "
             "switched it on and when is kept. Once on: a child whose date is near (the clinic's days before it, 14 if "
             "none is written) or past, with no upcoming booking, appears on the messages' «Today's work» under «Heart "
             "follow-up», and reception sends «Heart follow-up reminder» with one press (its wording from the message "
             "templates). The same family is not reminded again within 14 days, and a queued message is dropped once "
             "the family books or the reminder is switched off. «Children with septal defects» shows under the date: "
             "booked on such a day, reminder sent, or a «Send reminder» button. The visit alert «Heart follow-up "
             "overdue» is not tied to this switch and works as before."),
            ("<b>لوح الأورام (مراجعة ٩ ديسمبر):</b> <b>مساحة سطح الجسم</b> بتظهر في اللوح بمعادلة Mosteller من وزن "
             "وطول التمريض النهارده (من غير الاتنين مفيش رقم). وتنبيه <b>«حمى مع نقص العدلات»</b> بيشتغل لما العيادة تكتب "
             "في شاشة التنبيهات تلات أرقام: الحرارة من كام فأكتر، وعدد العدلات المطلق (ANC) أقل من كام (بوحدة المعمل)، والاتنين في آخر كام "
             "يوم؛ تحت التنبيه الحرارة والعدلات وتاريخ كل واحدة.",
             "<b>The oncology panel (review of 9 Dec):</b> the <b>body surface area</b> shows on the panel by the "
             "Mosteller formula from the nurse's weight and height today (none without both). The <b>«fever with "
             "neutropenia»</b> alert works once the clinic writes three numbers on the alerts screen: the "
             "temperature from, the absolute neutrophil count (ANC) below (in the lab's unit), and within how many days both were "
             "taken; under the alert, the temperature and the count with the date of each."),
            ("<b>لوح التطور والسلوك — «الدرجة ما اتحسنتش بعد جلستين» (١٠ ديسمبر):</b> اكتب في اللوح «برنامج التأهيل "
             "/ الجلسات» و«تاريخ بداية الجلسات»، والدرجة في «درجة تقييم الجلسة» (أو في خانة المقياس اللي العيادة "
             "ماشية بيه زي M-CHAT أو Vanderbilt). التنبيه ساكت لحد ما العيادة تكتب <b>جدول متابعة الجلسات</b> "
             "(الإعدادات ← لوحات التخصص ← التنبيهات ← «جدول متابعة الجلسات (التطور)»): كل سطر المقياس، والتحسن "
             "معناه الدرجة تقل ولا تزيد، وأقل تغيير له معنى، وبعد كام جلسة (٢ لو فاضية)، والبرنامج (فاضي = كل "
             "البرامج). خط الأساس آخر درجة يوم البداية أو قبله، وكل زيارة بعده فيها درجة جلسة؛ ولو التغيير أقل "
             "من رقم العيادة في الاتجاه اللي كتبته بيرن، وتحته الدرجتين بتاريخهم ورقم السطر.",
             "<b>The developmental panel — «score not better after two sessions» (10 Dec):</b> write «therapy "
             "programme» and «sessions started on» in the panel, and the score in «session assessment score» "
             "(or in the box of the scale the clinic uses, such as M-CHAT or Vanderbilt). The alert stays silent "
             "until the clinic writes its <b>sessions progress table</b> (Settings → specialty panels → alerts → "
             "«Sessions progress table (development)»): each row the scale, whether better means the score goes "
             "down or up, the smallest meaningful change, after how many sessions (2 if empty) and the programme "
             "(empty = every programme). The baseline is the last score on or before the start day and each "
             "later visit with a score is a session; a change smaller than the clinic's number in its direction "
             "fires, with both scores, their dates and the row number under it."),
            ("<b>لوح المناعة وجدول CDC للتطعيمات الحية (٩ ديسمبر):</b> في لوح المناعة اكتب «الغلوبولين كل كام يوم» "
             "مع «تاريخ آخر جرعة IVIG»، والجرعة الجاية بتظهر تحت اللوح؛ وتنبيه «جرعة الغلوبولين فات ميعادها» بيرن "
             "لما اليوم ده يعدّي. الطفل اللي مالوش مدة بيفضل التنبيه بتاعه بعدد الشهور اللي العيادة كتبته في شاشة "
             "التنبيهات. وصف الطفل في جدول CDC/ACIP 8-1 بييجي من قايمة المشاكل (نقص المناعة المشترك الشديد، "
             "المتغير الشائع، الورم الحبيبي المزمن، نقص IgA، نقص المتممة) أو من خانة «نوع نقص المناعة حسب جدول "
             "CDC» اللي الطبيب بيختارها. بعدها أي زرار تسجيل تطعيم حي يذكره الصف — في الزيارة أو في شاشة التطعيمات — "
             "بيسأل الأول («ممنوع حسب الجدول» أو «راجع حالة المناعة»)، ولو اتأكد بيتسجّل في سجل النشاط. وفي اللوح "
             "تنبيه «تطعيم حي مع نقص مناعة» لو تطعيم زي ده اتدّى من ساعة ما الصف اتكتب أو عليه الدور في الجدول. "
             "تحذير بس، والطبيب هو اللي يقرر.",
             "<b>The immunology panel and the CDC live-vaccine table (9 Dec):</b> on the immunology panel write "
             "«IVIG every (days)» with the last IVIG date, and the next dose day shows under the panel; the "
             "«IVIG overdue» alert fires once that day has passed. A child with no interval keeps the clinic's "
             "months from the alerts screen. The child's row in CDC/ACIP table 8-1 comes from the problem list "
             "(SCID, CVID, CGD, IgA deficiency, complement deficiency) or from the panel's «immunodeficiency type» "
             "the doctor picks. From then on every button that records a live vaccine the row names — in the "
             "visit or on the vaccination screen — asks first («contraindicated by the table» or «review immune "
             "status»), and a confirmed one is written to the activity log. The panel also has «live vaccine with "
             "immunodeficiency» when such a vaccine was given after the row was written or is due on the schedule. "
             "A warning only; the doctor decides."),
            ("<b>روشتة النظارة (٩ ديسمبر):</b> في لوح العيون اكتب المقاس لكل عين (Sph وCyl وAxis — الاستجماتيزم "
             "هو الـ Cyl بمحوره) والـ ADD والـ PD ونوع العدسة وملاحظاتها، وبعدين دوس <b>«اطبع روشتة النظارة»</b> تحت "
             "اللوح: ورقة لوحدها بترويسة العيادة وتوقيعها وختمها، بالأرقام زي ما اتكتبت. ولو عايزها في روشتة الأدوية "
             "كمان اختار «نعم» في «اطبع مقاس النظارة في الروشتة كمان»؛ ومكانها في الروشتة بيتغيّر من شاشة تصميم "
             "الروشتة زي باقي الأجزاء.",
             "<b>The glasses prescription (9 Dec):</b> on the eye panel write each eye's refraction (Sph, Cyl "
             "and Axis — astigmatism is the Cyl with its axis), the ADD, the PD, the lens type and its notes, "
             "then press <b>«Print glasses prescription»</b> under the panel: a sheet of its own with the "
             "clinic's letterhead, signature and stamp, the numbers as written. To have it on the medicines "
             "prescription too, choose «Yes» in «Print the glasses on the prescription too»; its place on the "
             "prescription is moved on the prescription layout screen like the other parts."),
            ("<b>لوح العيون (مراجعة ٨ ديسمبر):</b> المقاس (Sph/Cyl/Axis) وضغط العين وطول المحور بقى لكل عين "
             "خانة لوحدها زي الحدة. تحت اللوح <b>المكافئ الكروي</b> لكل عين (Sph + Cyl/2). القراءات القديمة اللي "
             "اتسجلت في خانة واحدة بتظهر تحت «قراءات قديمة من غير عين» — دوس «دي اليمنى» أو «دي اليسرى» "
             "لكل واحدة، والبرنامج ما بيخمّنش. وتنبيه <b>«كسل العين ما اتحسنش»</b>: اكتب «العين الكسلانة» و«تاريخ "
             "بداية الرقعة»، والعيادة تكتب المدة بالأسابيع في شاشة التنبيهات؛ بعدها لو حدة العين دي ما اتحسنتش "
             "ولا سطر عن يوم البداية بيرن.",
             "<b>The eye panel (review of 8 Dec):</b> refraction (Sph/Cyl/Axis), intraocular pressure and "
             "axial length now have a box for each eye, like acuity. Under the panel, each eye's "
             "<b>spherical equivalent</b> (Sph + Cyl/2). Old readings recorded in a single box show under "
             "«Old readings with no eye» — press «This is the right» or «This is the left» for each; the "
             "program does not guess. The <b>«amblyopia not better»</b> alert: write «Amblyopic eye» and "
             "«Patching started on», and the clinic writes the period in weeks on the alerts screen; after "
             "it, if that eye's acuity is not one line better than on the start day, it fires."),
            ("<b>Z-score الشرايين التاجية:</b> في لوح القلب اكتب قطر LMCA وLAD وLCx وRCA بالمللي، "
             "واختار النموذج من خانة «نموذج Z-score التاجي»: الكوري (J Korean Med Sci 2024، حسب الجنس "
             "وBSA بـ DuBois)، أو Boston (McCrindle، Circulation 2007، من غير LCx)، أو Dallaire "
             "(J Am Soc Echocardiogr 2011) — والاتنين دول بـ BSA بمعادلة Haycock. كل نموذج لوحده ومفيش "
             "متوسط بينهم، واسم النموذج مكتوب جنب الأرقام. الاختيار بيفضل للطفل في الزيارات الجاية علشان "
             "المتابعة تتقري بنفس النموذج، ومن غير اختيار خالص بيتحسب بالكوري. تصنيف AHA 2017 (مفيش "
             "إصابة، توسّع، تمدد صغير، متوسط، كبير/عملاق — و٨ مم فأكتر عملاق مهما كان Z) بيظهر مع Boston "
             "والكوري، ومع Dallaire لأ — اختار Boston للتصنيف.",
             "<b>Coronary artery Z scores:</b> on the cardiology panel write the LMCA, LAD, LCx and "
             "RCA diameters in mm, and choose the model in «Coronary Z-score model»: Korean (J Korean "
             "Med Sci 2024, by sex, BSA by DuBois), Boston (McCrindle, Circulation 2007, no LCx) or "
             "Dallaire (J Am Soc Echocardiogr 2011) — the last two with BSA by Haycock. Each model on "
             "its own, never averaged, its name beside the numbers. The choice stays with the child "
             "for later visits so follow-up is read on the same model; with no choice ever made, the "
             "Korean model is used. The AHA 2017 class (none, dilation, small, medium, large/giant — "
             "8 mm or more is giant whatever the Z) shows with Boston and the Korean model, not with "
             "Dallaire — choose Boston for the class."),
            ("<b>الزيارة العادية هي الأساس.</b> الشكوى والفحص والعلامات "
             "الحيوية والتشخيص والخطة موجودين دايمًا وما بيتغيروش بالتخصص — "
             "ده اللي بيخلّي ملف الطفل واحد، وطبيب الأسنان يشوف إن عنده فتحة "
             "في القلب. القالب طبقة صغيرة فوق ده، بيزوّد قياسات التخصص بس.",
             "<b>The ordinary visit is the base.</b> Complaint, examination, "
             "vitals, diagnosis and plan are always there and do not change "
             "with the specialty \u2014 that is what keeps the child's file "
             "one file, and lets the dentist see that this child has a hole "
             "in the heart. A panel is a small layer on top, adding that "
             "specialty's measurements and nothing else."),
            ("<b>مين بيقرر اللي يظهر.</b> المدير بيعلّم في إعدادات الطبيب "
             "(المستخدمون ← الأطباء ← الطبيب) القوالب اللي بيشتغلها — وممكن "
             "يبقى أكتر من واحد: أطفال عام + جهاز هضمي، أو عام + حديثي ولادة "
             "+ حساسية صدر. واحد منهم بيتعلّم «يفتح عليه» علشان مش تدوّر كل "
             "مرة. طبيب ما اتعلّمش ليه أي قالب شاشته هي الزيارة العادية من "
             "غير القسم ده خالص.",
             "<b>Who decides what shows.</b> An admin ticks, in the doctor's "
             "own setup (Users \u2192 Doctors \u2192 the doctor), which "
             "panels that doctor works \u2014 and it can be several: general "
             "paediatrics with gastroenterology, or general with newborn care "
             "and asthma. One of them is marked \u201copens on\u201d so "
             "nobody hunts for it forty times a day. A doctor with none "
             "ticked gets the ordinary visit with no panel section at all."),
            ("<b>في الزيارة.</b> القوالب بتظهر كشرايط فوق بعض — تدوس على "
             "الشريط فتظهر خانات القالب فورًا من غير حفظ. تقدر تسجّل في أكتر "
             "من قالب في نفس الزيارة: الطفل جه مرة واحدة، وكل قراءة بتتحفظ "
             "باسم القالب اللي اتسجلت منه، فالملف بيفضل عارف القياس ده جه "
             "من أنهي تخصص.",
             "<b>In the visit.</b> The panels appear as chips; pressing one "
             "shows its boxes at once, with no save in between. You can "
             "record under more than one panel in the same visit \u2014 the "
             "child came once \u2014 and every reading is stored under the "
             "panel it was entered from, so the file keeps knowing which "
             "specialty took which measurement."),
            ("<b>الطي.</b> السهم جنب العنوان بيطوي القسم كله لما مش محتاجه، "
             "والشاشة بتقصر. الطي بيتفكر لحد ما تفتحه تاني، وما بيخبّيش حاجة: "
             "العنوان بيفضل يقول مسجّل في كام قالب، والقراءات كلها بتتحفظ "
             "زي ما هي سواء القسم مفتوح أو مطوي.",
             "<b>Folding.</b> The chevron beside the heading puts the whole "
             "section away when you do not need it, and the screen gets "
             "shorter. The fold is remembered until you open it again, and "
             "it hides nothing: the heading keeps saying how many panels "
             "carry something, and every reading is saved whether the "
             "section is open or shut."),
            ("<b>قالب اتشال.</b> لو المدير شال قالب من قايمة الطبيب، القراءات "
             "اللي اتسجلت تحته بتفضل في الملف وفي زياراتها زي ما هي — "
             "الإعداد بيقول تسأل إيه بعد كده، مش بيعدّل في زيارات خلصت.",
             "<b>A panel taken away.</b> If an admin unticks a panel, the "
             "readings recorded under it stay in the file and on their "
             "visits, untouched \u2014 the setting says what to ask next, it "
             "does not edit finished visits."),
            ("<b>التنبيهات، والرقم رقمك انت.</b> الاستبيان سأل كل تخصص "
             "«البرنامج ينبّهك إمتى؟» وردّ بمية وتلات تنبيهات. اللي منهم حد "
             "رقمي — السكر التراكمي فوق كذا، الأكسجين تحت كذا — الاستبيان "
             "نفسه رفض يدّي رقم («لا يوجد رقم موحّد»)، والبرنامج ما "
             "بيخترعش رقم إكلينيكي. فالتنبيهات دي كانت معلنة ومش شغالة "
             "<b>ومكانش فيه مكان أصلاً تكتب فيه رقمك</b> — ميزة متعملة "
             "ومفيش باب ليها.",
             "<b>The alerts, and the number is yours.</b> The survey asked "
             "each specialty when the program should warn them and got a "
             "hundred and three alerts back. The ones that are a threshold "
             "\u2014 HbA1c above, saturation below \u2014 the survey itself "
             "refused to supply a figure for (\u201cthere is no single "
             "number\u201d), and this program does not invent clinical "
             "numbers. So they were declared and dormant, <b>and there was "
             "nowhere to write your own figure</b>: a feature built with no "
             "door to it."),
            ("<b>البرنامج بيقول بيبص على إيه، والعيادة بتقول إمتى تقلق.</b> "
             "الكتالوج بيقول التنبيه ده بيقرا تحليل بكوده، ولا علامة حيوية، "
             "ولا قراءة من القالب، ولا عمر الطفل، ولا طلب فحص ماجاش عليه رد — "
             "ومفيش رقم واحد في الكتالوج كله. الرقم بيتكتب من «أرقام تنبيهات "
             "التخصصات»، وهو صف في قاعدة بيانات العيادة، فالتحديث عمره ما "
             "بيلمسه.",
             "<b>The program says what it looks at; the clinic says when to "
             "worry.</b> The catalogue names a lab test by its code, a vital "
             "sign, a reading the panel takes, the child\u2019s age, or an "
             "order that never came back \u2014 and carries no number "
             "anywhere. The figure is written on the specialty-alerts screen "
             "and lives as a row in the clinic\u2019s own database, which an "
             "update never touches."),
            ("<b>خانة فاضية = التنبيه مش شغال، زي ما كان بالظبط.</b> ونسخة "
             "جديدة مفيهاش ولا رقم، فما بتشتغلش ولا تنبيه من دول. والشاشة "
             "بتقول كمان اللي مستني على حاجة تانية — مقارنة بين زيارتين، أو "
             "قاعدة معرفة أدوية، أو حاجة الطبيب بس اللي بيلاحظها — عشان "
             "العيادة اللي ملّت أربع أرقام تعرف إن الباقي مش إعداد ناقص "
             "عليها.",
             "<b>An empty box means the alert is dormant, exactly as it "
             "was.</b> A fresh install has no numbers and therefore none of "
             "these alerts. The screen also says which of the rest are "
             "waiting on something else \u2014 a comparison between two "
             "visits, a drug knowledge base, or something only a person can "
             "notice \u2014 so a clinic that filled in four numbers is not "
             "left thinking the others are a setting they missed."),
        ],
    },
    {
        # Opt-in like the two above, and for a sharper reason: this is a ward
        # screen. A clinic that sees children one at a time has no rounds at
        # all, and would be taught a department it does not run.
        "key": "observations",
        "module": "observations",
        "icon": "activity",
        "title": ("الملاحظات المتكررة", "Repeated observations"),
        "lines": [
            ("<b>ليه موجودة.</b> العلامات الحيوية في الزيارة قراءة واحدة — "
             "وده صح للعيادة الخارجية. الطفل اللي تحت الملاحظة في الطوارئ أو "
             "في الحضانة بيتقاس كل ربع ساعة أو كل ساعة حسب طلب الطبيب، والقسم "
             "ده هو اللي بيسجّل ده من غير ما يلمس قراءة الزيارة.",
             "<b>Why it exists.</b> A visit keeps one set of vitals, which is "
             "right for an outpatient. A child under observation in emergency "
             "or in an incubator is measured every fifteen minutes or every "
             "hour as the doctor asked, and this is where that is recorded "
             "\u2014 without touching the visit's own reading."),
            ("<b>الطبيب بيطلب، والتمريض بيسجّل.</b> الطبيب بيحدد كل قد إيه من "
             "قايمة ثابتة (ربع ساعة، نص ساعة، ساعة، ساعتين، أربع، تمانية). "
             "التمريض بيسجّل القراءة. تغيير المدة بيوقف الطلب القديم ويفتح "
             "طلب جديد، علشان الملف يفضل قايل الطفل كان بيتراقب إزاي في كل "
             "ساعة من إقامته.",
             "<b>The doctor orders, nursing records.</b> The doctor picks how "
             "often from a fixed list (15, 30, 60, 120, 240 or 480 minutes) "
             "and nursing records the readings. Changing the interval stops "
             "the old order and starts a new one, so the file keeps saying "
             "how closely the child was being watched at every hour of the "
             "stay."),
            ("<b>اللوحة بتقول مين اتأخر.</b> مش «آخر قراءة كانت إيه» — ده "
             "الجدول بيقوله. اللوحة بتقول مين معملوش قياس بقى له أطول من اللي "
             "الطبيب طلبه، والتأخير محسوب بالنسبة للمدة نفسها: تلات دقايق "
             "تأخير على ربع ساعة تأخير، وعلى أربع ساعات مش حاجة.",
             "<b>The board says who is overdue.</b> Not \u201cwhat was the "
             "last reading\u201d \u2014 the table says that. It says who has "
             "not been measured for longer than the doctor asked, and "
             "lateness is measured against the interval itself: three minutes "
             "past a quarter-hourly round is late, and past a four-hourly one "
             "is nothing."),
            ("<b>الأرقام بتتقرا بنفس قواعد العيادة.</b> الحرارة والنبض "
             "والتنفس والأكسجين بتتلوّن بنفس الجداول اللي شاشة الكشف "
             "بتستعملها، مش بجدول تاني — علشان الطفل ما يبقاش أصفر في شاشة "
             "وأخضر في شاشة تانية وكل واحدة مظبوطة لوحدها.",
             "<b>The numbers are read by the clinic's own rules.</b> "
             "Temperature, pulse, respiratory rate and saturation are "
             "coloured by the same tables the consultation screen uses, not "
             "by a second set \u2014 so a child cannot be amber on one screen "
             "and green on another with each screen individually correct."),
            ("<b>قراءة فاضية مترفض.</b> لو محدش قاس حاجة، مفيش صف بيتحفظ: "
             "الصف الفاضي بيقفل تنبيه التأخير من غير ما حد يكون قرّب من "
             "الطفل. جملة ملاحظة لوحدها («نايم ومرتاح») تبقى قراءة.",
             "<b>An empty reading is refused.</b> If nothing was measured, "
             "nothing is saved: an empty row would silence the lateness "
             "warning while nobody had been near the child. A note on its "
             "own (\u201csleeping, comfortable\u201d) counts as an "
             "observation."),
        ],
    },
    {
        # Opt-in, and the sharpest case of it: a clinic seeing outpatients has
        # no beds at all. Switched on by the wizard for anybody who says they
        # run a ward, an emergency, incubators or intensive care.
        "key": "beds",
        "module": "beds",
        "icon": "hospital",
        "title": ("الأسرّة والإقامة", "Beds and admissions"),
        "lines": [
            ("<b>القساطر والأنابيب (GAHAR CSS.03):</b> في صفحة الإقامة كل قسطرة "
             "بنوعها ومكانها وملصقها و<b>مكان الطرف بعد الأشعة</b> وعدد أيامها. "
             "القسطرة السُّرّية اتنين: <b>وريد سُرّي (UVC)</b> و<b>شريان سُرّي "
             "(UAC)</b>، والشرياني بيتحسب عالي الخطورة ولازم ملصق زي أي قسطرة "
             "شريانية. «سُرّية» اتسجّلت قبل كده بيظهر جنبها زرارين «وريد» و«شريان»، "
             "ولحد ما حد يختار بتتعامل عالية الخطورة. وخريطة القساطر بتظهر على لوحة "
             "القسم (الحضّانات والعناية) جنب كل طفل علشان التسليم. ومن «مدة القساطر "
             "حسب سياسة المستشفى» الأدمن بيكتب أقصى مدة لكل نوع؛ اللي توصلها بتظهر في "
             "لوحة المتابعة. من غير رقم المستشفى مفيش تنبيه.",
             "<b>Lines and tubes (GAHAR CSS.03):</b> on the stay page each line "
             "with its kind, site, label, <b>tip position after the X-ray</b> and "
             "days in. The umbilical line is two kinds: <b>umbilical venous (UVC)</b> "
             "and <b>umbilical arterial (UAC)</b>; the arterial one counts as "
             "high-risk and needs a label like any arterial line. An «umbilical» "
             "recorded before shows «venous» and «arterial» buttons, and until "
             "someone picks it is treated as high-risk. The catheter map shows on "
             "the department board (incubators, intensive care) beside each child "
             "for handover. In «Line dwell limits by hospital policy» an "
             "administrator writes the longest each kind may stay; a line that "
             "reaches it shows on the watch board. No hospital number, no alert."),
            ("<b>خريطة الأسرّة الحية:</b> كل سرير مرسوم بشكله — سرير، سرير "
             "رعاية، حضّانة، كبسولة، ترولي — وجنب كل طفل التشخيص وعدّاد الإقامة "
             "(ساعات في القسم اللي بيتحاسب بالساعة، وأيام في الباقي). فوق كل "
             "قسم إشغاله دلوقتي وفي آخر ٣٠ يوم. دوس على سرير فيه طفل تشوف "
             "التشخيص والعلاج الشغّال والتحاليل والأشعة المستنية واللي خلص، "
             "ودوس على سرير فاضي تدخّل طفل برقم ملفه. والخريطة بتتحدّث "
             "لوحدها. والقسم اللي مابقاش مستخدم يتقفل بسبب «مابقاش مستخدم» "
             "ويختفي منها أول ما يفضى.",
             "<b>The live bed map:</b> each bed drawn as what it is — bed, "
             "ICU bed, incubator, capsule, trolley — with each child's "
             "diagnosis and how long they have stayed (hours in a unit billed "
             "by the hour, days elsewhere). Each unit shows how full it is now "
             "and over the last 30 days. Tap a taken bed for the diagnosis, "
             "current drugs, and the tests and imaging waiting or back; tap a "
             "free one to admit a child by file number. It updates itself. A "
             "unit no longer used is closed with the reason «No longer used» "
             "and leaves the map once it is empty."),
            ("<b>إقرار الدخول على الشاشة:</b> بعد ما تدخّل طفل من الخريطة، "
             "الشاشة بتعرض إقرار الدخول لولي الأمر يقراه ويأكّد إنه فهمه "
             "ويوقّع بصباعه. الكلام هو نص «الدخول والإقامة» في الموافقات، "
             "والمستشفى تعدّله من إعدادات نصوص الموافقات بقواعدها (الزيارة، "
             "المرافق…). والسرير اللي إقراره لسه ما اتوقّعش عليه علامة «مستني "
             "توقيع».",
             "<b>Admission consent on the screen:</b> after admitting from "
             "the map, the screen shows the guardian the admission consent to "
             "read, confirm and sign with a finger. The words are the "
             "«Admission and stay» consent text, which the hospital edits "
             "with its own rules (visiting, companions…) in the consent "
             "wording settings. A bed whose consent is not signed yet is "
             "marked «awaiting signature»."),
            ("<b>القسم لطاقمه:</b> من «تجهيز الأقسام» ← «طاقم القسم» تختار "
             "الأطباء والتمريض بتوع كل قسم. اللي مش من الطاقم بيشوف في الخريطة "
             "إن السرير مشغول بس، ولو محتاج يفتح الحالة (نبطشية، استدعاء) بيكتب "
             "السبب، وبتفتحله ١٢ ساعة وبيتسجّل باسمه، والمدير بيشوف السجل تحت "
             "في نفس الشاشة. القسم اللي مالوش طاقم بيفضل مفتوح للكل زي الأول.",
             "<b>A unit kept to its team:</b> under «Units and beds» → «Unit "
             "team», choose each unit's doctors and nurses. Anyone else sees on "
             "the map that a bed is taken, and to open the case (on call, a "
             "call to help) writes a reason — it opens for 12 hours under their "
             "name, and the manager reads the log on the same screen. A unit "
             "with no team stays open to everyone, as before."),
            ("<b>اسم اتكتب غلط بيتصلّح:</b> من «تجهيز الأقسام» زرار «تعديل» "
             "جنب كل قسم وحيّز وسرير — الاسم، ونوع الحيّز (غرفة/بارتشن) ونوع "
             "السرير (سرير/حضّانة/كبسولة). حتى لو نام فيه أطفال: الإقامة "
             "بتشاور على السرير نفسه مش على اسمه. والمسح بس للي عمره ما اتسكن.",
             "<b>A name typed wrong can be fixed:</b> in the ward setup, Edit "
             "beside every unit, space and bed changes the name, the space's "
             "kind (room, partition) and the bed's kind (bed, incubator, "
             "capsule), even where children have stayed: a stay points at the "
             "bed, not at its name. Deleting is only for what was never used."),
            ("<b>الإقامة مش زيارة.</b> الزيارة الخارجية بتبتدي وتخلص في يوم "
             "واحد، وده صح ليها. الإقامة بتمتد أيام، وبتنتهي بقرار (خروج، أو "
             "تحويل لمستشفى تانية)، وفي كل ساعة منها الطفل في <b>مكان</b>. "
             "وملف الطفل يفضل واحد: التنويم بيظهر في نفس الملف زي الزيارة "
             "بالظبط، مش في نظام موازي.",
             "<b>A stay is not a visit.</b> An outpatient visit starts and "
             "ends on one day, which is right for it. A stay runs across "
             "days, ends in a decision (home, or a transfer to another "
             "hospital), and at every hour of it the child is in a "
             "<b>place</b>. The child's file stays one file: an admission "
             "shows up in it exactly as a visit does, not in a parallel "
             "system."),
            ("<b>القسم ← الحيّز ← السرير.</b> الحيّز مش «غرفة» بس، لأن "
             "الطوارئ بارتشنات والداخلي غُرف والعناية صالة مفتوحة فيها "
             "بارتشن عزل أو اتنين. والسرير له نوع: سرير، سرير حديثي ولادة، "
             "حضّانة، كبسولة نقل، ترولي طوارئ. الأقسام الأربعة بتشتغل على "
             "نفس الشكل ده، بيختلفوا في كثافة الملاحظة مش في شكل المكان.",
             "<b>Unit → space → bed.</b> The middle level is a *space* and "
             "not simply a room: emergency runs on partitions, the ward on "
             "rooms, intensive care is an open bay with one or two isolation "
             "partitions. A bed has a kind — bed, cot, incubator, transport "
             "capsule, emergency trolley. All four departments run on that "
             "same shape and differ by how closely a child is watched, not "
             "by what a place is."),
            ("<b>العزل خاصية للحيّز مش للسرير.</b> اللي بيعزل الطفل هو "
             "الحيطة اللي حواليه. صالة فيها ست أسرّة وواحد متعلّم عليه "
             "«معزول» دي معلومة بتكدب. فلما تسأل «فيه مكان عزل فاضي؟» "
             "البرنامج بيرد من الحيّز.",
             "<b>Isolation belongs to the space, never to the bed.</b> What "
             "isolates a child is the walls around them. A bay of six beds "
             "with one marked \u201cisolated\u201d is information that lies. "
             "So \u201cis there an isolation space free?\u201d is answered "
             "from the space."),
            ("<b>الإشغال محسوب مش متخزّن.</b> السرير فاضي لما ما يبقاش عليه "
             "إقامة مفتوحة — مفيش خانة «مشغول» في أي مكان، ولا المفروض تبقى: "
             "الفلاج ده بيبعد خروج واحد اتنسي عن قسم بيقول إنه مليان وتلات "
             "أسرّة فاضية، والتمريض بيبطّل يصدّق الشاشة في أسبوع.",
             "<b>Occupancy is counted, never stored.</b> A bed is free when "
             "no stay is open on it \u2014 there is no \u201coccupied\u201d "
             "column anywhere and there must never be one. A flag is one "
             "forgotten discharge away from a ward that reports itself full "
             "with three beds standing empty, and the staff stop believing "
             "the screen within a week."),
            ("<b>النقلة بتتسجّل، والسرير ما بيتمسحش.</b> الطفل لما ينتقل من "
             "صالة لحيّز عزل، الصف القديم بيفضل بساعاته والجديد بيفتح — "
             "علشان سؤال «كان فين يوم الأربع؟» يبقى له إجابة. والسرير بيتوقف "
             "عن الخدمة وبيرجع، وما بيتمسحش أبدًا: إقاماته هي إشغال الشهر "
             "اللي فات. والكبسولة بتتحرّك والإقامة بتفضل مفتوحة — الطفل نزل "
             "أشعة، ما خرجش.",
             "<b>A move is recorded, and a bed is never deleted.</b> When a "
             "child moves from a bay into an isolation space, the old row "
             "keeps its hours and a new one opens \u2014 so "
             "\u201cwhere were they on Wednesday?\u201d has an answer. A "
             "bed goes out of service and comes back, never deleted: its "
             "stays are last month's occupancy. And a transport capsule "
             "moves with the stay still open \u2014 the baby went down to "
             "X-ray, they did not leave."),
            ("<b>مين بيعمل إيه.</b> التنويم والنقل والخروج شغل إكلينيكي: "
             "الأطباء والتمريض ومدير العيادة. أما بناء المكان نفسه — قسم "
             "جديد، غرفة، سرير — فده للمدير، وبيتعمل من شاشة الإعداد مش من "
             "تحديث: العيادة اللي بتضيف حضّانة رقم ٧ بتعملها يوم التلات "
             "الجاي.",
             "<b>Who does what.</b> Admitting, moving and discharging are "
             "clinical acts: doctors, nursing and whoever runs the clinic. "
             "Building the place itself \u2014 a unit, a room, a bed \u2014 "
             "is the owner's, and it is done from the setup screen rather "
             "than from a release: a clinic adding incubator number seven "
             "does it on a Tuesday afternoon."),
        ],
    },
    {
        "key": "beds_drugs",
        "module": "beds",
        "icon": "capsule",
        "title": ("دورة الدواء", "The drug round"),
        "lines": [
            ("<b>الحساسية واختبار الجلد والجرعة بالوزن (د-١ لـ د-٣):</b> لو الطفل عنده "
             "حساسية من الدوا أو عيلته بيظهر تحذير أحمر (أو أصفر لعيلة ممكن تتفاعل) في شيت "
             "الدوا ودورة الدوا وشاشة الصيدلي. المضاد الحيوي العضل أو الوريد أول جرعة منه "
             "في الإقامة بتستنى نتيجة اختبار الجلد — مرة واحدة لكل دوا: بعدها الجرعات وأي "
             "أمر تاني لنفس الدوا ما بيسألوش. الإيجابي ما يتدّاش وبيتكتب في حساسية الطفل. "
             "وفوق شيت الدوا وزن الطفل وتاريخه (أو خانة توزنه النهارده)، وأول ما الدكتور "
             "يختار الدوا بتظهر الجرعة حسب قواعد البرنامج لوزنه بزرار «استخدمها».",
             "<b>Allergy, skin test and dose by weight:</b> an allergy to the "
             "drug or its family shows in red (amber for a cross-reacting family) on the "
             "drug chart, the drug round and the pharmacist's screen. The first dose of an "
             "IM or IV antibiotic in the stay waits for the skin test result — once per "
             "drug: later doses, and another order for the same drug, do not ask again. "
             "A positive one is not given and is written on the child's allergies. Above "
             "the chart, the child's weight and its date (or a box to weigh them today); "
             "as soon as the doctor picks the drug, the dose by the program's rules for "
             "that weight shows with «Use it»."),
            ("<b>العلامات الحيوية في صفحة الإقامة (د-٤):</b> في تاب «الإقامة» جدول كل "
             "القراءات من ساعة الدخول — من اللوحة أو شاشة الملاحظة أو من هنا — كل رقم ملوّن "
             "بحدود سنّ الطفل وجنبه سهم طالع ولا نازل، وتحته «سجّل قراءة».",
             "<b>Vital signs on the stay:</b> the «Stay» tab lists every reading since "
             "admission — from the board, the observation chart or here — each coloured by "
             "the child's age band with an arrow for which way it moved, and «Record a "
             "reading» below."),
            ("<b>دعم التنفس والضغط (ع-١):</b> في «سجّل قراءة» خانتين للضغط واختيار نوع "
             "الأكسجين (هوا عادي، أنبوبة أنف، ماسك، CPAP، تنفس صناعي)، وبيظهروا في جدول "
             "العلامات. واللوحة بتقول جنب الطفل لو آخر قراءة كانت على CPAP أو جهاز.",
             "<b>Breathing support and blood pressure:</b> «Record a reading» takes the "
             "blood pressure and the oxygen support (room air, nasal, mask, CPAP, "
             "ventilator), and both show in the readings table. The board says, beside "
             "the child, when the last reading was on CPAP or a ventilator."),
            ("<b>جهاز التنفس (ع-٢):</b> في صفحة إقامة العناية والحضّانات كارت «جهاز التنفس»: "
             "الطبيب يكتب الوضع وFiO2 وPEEP والمعدّل وPIP والحجم وPS وTi والتدفق — كل تغيير "
             "صف، وفوق «دلوقتي» بآخر إعداد، وعلامة «اتشال من الجهاز» لما يتشال. البرنامج "
             "ما بيقترحش إعدادات، وبيرفض بس رقم مفيش جهاز بيتظبط عليه.",
             "<b>Ventilator:</b> on an intensive care or incubator stay, a «Ventilator» card: "
             "the doctor writes the mode, FiO2, PEEP, rate, PIP, volume, PS, Ti and flow — each "
             "change a row, «Now» above with the latest, and «Taken off the machine» when it "
             "stops. The program suggests no settings and refuses only a number no machine "
             "can be set to."),
            ("<b>حاسبة التسريب المستمر (ع-٣):</b> في أمر الدوا تحت «معدّل التسريب»: الطبيب "
             "يكتب الجرعة ووحدتها (مكجم/كجم/دقيقة، مكجم/كجم/ساعة، مجم/كجم/ساعة، وحدة/كجم/ساعة) "
             "واللي في السرنجة (كام مجم في كام مل)، والبرنامج يحسب المل/ساعة من آخر وزن، وزرار "
             "«حطّها في معدّل التسريب». حساب بس — البرنامج ما عندوش جرعة، والطبيب بيأكّد.",
             "<b>Continuous infusion calculator:</b> in the drug order under «Rate»: the doctor "
             "writes the dose and its unit (mcg/kg/min, mcg/kg/h, mg/kg/h, units/kg/h) and "
             "the syringe (so many mg in so many mL); the program works out mL an hour from "
             "the latest weight, with «Put it in the rate». Arithmetic only — the program "
             "has no dose, and the doctor confirms."),
            ("<b>لوحة الحضّانات (ح-١):</b> جنب كل مولود يوم كام من عمره، والعمر من أول آخر "
             "دورة (PMA: أسابيع الحمل عند الولادة + الأيام من ساعتها)، والوزن النهارده قصاد "
             "وزن الولادة بالنسبة المئوية. حساب من اللي متسجّل.",
             "<b>The incubator board:</b> beside each baby, the day of life, the "
             "postmenstrual age (gestation at birth plus the days since) and today's weight "
             "against the birth weight in per cent — worked out from what is recorded."),
            ("<b>نوبات A/B/D (ح-٢):</b> في صفحة إقامة الحضّانة تاب «التمريض والتقييم»: الممرضة "
             "بتسجّل كل نوبة توقّف تنفس أو بطء قلب أو نقص أكسجين (أو أكتر من واحدة مع بعض)، "
             "مدتها وأقل نبض وأقل أكسجين ورجع بإيه. العدد في آخر ٢٤ ساعة ظاهر فوق وعلى لوحة "
             "الحضّانات. البرنامج ما بيحطش حد للعدد.",
             "<b>A/B/D episodes:</b> on an incubator stay's «Nursing» tab the nurse records "
             "each apnoea, bradycardia or desaturation (or more than one together), its "
             "duration, the lowest heart rate and saturation, and what brought the baby back. "
             "The count for the last 24 hours shows above and on the incubator board. The "
             "program sets no limit for the count."),
            ("<b>العلاج الضوئي (ح-٣):</b> في إقامة الحضّانة «شغّل الضوء» بنوعه (لمبة، لمبتين، "
             "مكثّف، بطانية) والساعة، و«وقّف الضوء». الصفحة بتقول كل جلسة وساعاتها والإجمالي، "
             "ولوحة الحضّانات بتقول «تحت الضوء من …» جنب المولود.",
             "<b>Phototherapy:</b> on an incubator stay, «Light on» with its kind (single, "
             "double, intensive, blanket) and time, and «Light off». The page lists each "
             "session with its hours and the total; the incubator board says «Under the "
             "light since …» beside the baby."),
            ("<b>السوائل بالمل/كجم (ح-٤):</b> ميزان السوائل بيقول كمان الداخل بالمل/كجم في "
             "آخر ٢٤ ساعة من آخر وزن — ولو الإقامة لسه أقصر بيقول في كام ساعة. حساب بس.",
             "<b>Fluids per kilo:</b> the fluid balance also says what went in, in mL/kg over "
             "the last 24 hours from the latest weight — or over how many hours, for a "
             "shorter stay. Arithmetic only."),
            ("<b>ميزان السوائل (د-٥):</b> في تاب «التمريض والتقييم» الممرضة بتكتب الداخل "
             "(بالفم، رضعة/أنبوبة، محاليل، دم) والخارج (بول، ترجيع، براز، درنقة، شفط معدة) "
             "بالمللي وبالساعة اللي حصل فيها. فوق: مجموع آخر ٢٤ ساعة والفرق، والبول مل/كجم/ساعة "
             "من آخر وزن، وتحت يوم بيوم. المقدار الغلط بيتشطب ويفضل ظاهر. البرنامج ما بيحطش "
             "حدود — قراءة الأرقام للدكتور.",
             "<b>Fluid balance:</b> on the «Nursing» tab the nurse writes what went in "
             "(by mouth, feed/tube, IV fluids, blood) and what came out (urine, vomit, stool, "
             "drain, gastric aspirate) in millilitres, at the hour it happened. Above: the last "
             "24 hours' totals and the difference, and urine in mL/kg/h from the latest weight; "
             "below, day by day. A wrong amount is struck through and stays visible. The "
             "program sets no limits — reading the numbers is the doctor's."),
            ("<b>ملخّص الخروج المطبوع (د-٦):</b> من تاب «الخروج» ← طباعة الملخّص: فيه "
             "عناصره التسعة، وتحت التعليمات مربع أحمر «ارجعوا الطوارئ فوراً لو…» بنفس كلام "
             "المستشفى اللي في الإعدادات (هو نفسه اللي في ورقة الطوارئ). لو فاضي بيتطبع مكان "
             "فاضي الدكتور يكتب فيه بإيده، وتحت توقيع الدكتور والأهل.",
             "<b>The printed discharge summary:</b> from the «Discharge» tab ← print the "
             "summary: its nine elements, and under the instructions a red box «Come back to "
             "emergency at once if…» in the hospital's own words from settings (the same text "
             "as the emergency paper). Left empty, a blank is printed for the doctor's hand, "
             "with the doctor's and the family's signatures below."),
            ("<b>ورقة التاريخ المرضي (للملف):</b> في «التقييم الطبي الأولي» على صفحة الإقامة: "
             "«التاريخ الغذائي ومراجعة الأجهزة» — التاريخ الغذائي، والأجهزة الـ١٦ (عام، الرأس، "
             "العين، الأذن، الأنف، الحلق، الرقبة، التنفسي، القلب، الهضمي، البولي والتناسلي، "
             "النساء، الدم، الليمفاوي، العضلات والعظام، العصبي والنفسي) — وصف لكل جهاز حتى لو "
             "طبيعي، وتتعدّل طول الإقامة. و«ورقة التاريخ المرضي» بتطبع صفحتين: الطفل والغرفة "
             "والطبيب المعالج والقسم والأكل والوزن والطول وقت الدخول، الشكوى وظروف الدخول، المرض "
             "الحالي، التاريخ السابق والعائلي والغذائي، وفي الصفحة التانية مطابقة الأدوية عند "
             "الدخول (مستمر/اتعدّل/اتوقف والملاحظة) ومشاكل الأدوية اللي سجّلها الصيدلي، ومراجعة "
             "الأجهزة. اللي مش مكتوب بيطلع سطور فاضية للقلم، ومراجعة الأجهزة ما بتحسبش التقييم "
             "الأولي كأنه اتعمل.",
             "<b>Medical history record (for the file):</b> in «Initial medical assessment» on "
             "the stay: «Nutritional history and systems review» — the nutritional history and "
             "the sixteen systems (general, head, eye, ear, nose, throat, neck, respiratory, "
             "cardiovascular, gastrointestinal, genito-urinary, gynecological, hemopoietic, "
             "lymphatic, musculo-skeletal, neuro-psychiatric) — a description for each even when "
             "normal, editable through the stay. «Medical history record» prints two pages: the "
             "child, room, treating doctor, department, diet, weight and height on admission, "
             "the complaints and circumstance of admission, the present illness, past, family "
             "and nutritional history; on the second page the medication reconciliation at "
             "admission (continued/modify/stopped and remarks) with the drug-related problems "
             "the pharmacist recorded, and the systems review. What is not written prints as "
             "blank lines for a pen, and a systems review does not count as the initial "
             "assessment being done."),
            ("<b>امسح السوار (د-٨):</b> فوق لوحة القسم ودورة الدوا خانة «امسح السوار»: "
             "بقارئ الباركود أو بكاميرا الموبايل، والمسحة بتفتح الطفل على تاب العلاج. وجنب "
             "«انعطى» وتعليق كيس الدم وسحب العينة خانة للسوار: سوار طفل تاني بيترفض ويتقال "
             "اسمه، والمسحة الصح بتتسجّل مع الجرعة. المستشفى بتختار من الإعدادات: «اختياري» "
             "(من غير مسح عادي)، «إجباري» (من غير مسح ما بيتسجّلش)، أو «مقفول». طفل العيادة "
             "ما بيلبسش سوار، فسحب عينته عمره ما بيسأل عنه.",
             "<b>Scan the wristband:</b> above the department board and the drug round "
             "a «Scan the wristband» box — a barcode reader or a phone camera; the scan opens "
             "the child on the treatment tab. Beside «Given», hanging a blood bag and drawing "
             "a sample, a band box: another child's band is refused and named, the right "
             "scan is recorded with the dose. The hospital chooses in settings: «Optional» "
             "(no scan is allowed), «Required» (nothing is recorded without one) or «Off». "
             "A clinic child wears no band, so their sample is never asked for one."),
            ("<b>الأمر حاجة والجرعة حاجة تانية.</b> الطبيب بيكتب أمر ثابت — "
             "الدوا والجرعة وكل كام ساعة — والتمريض بيسجّل كل جرعة: اتعطت، "
             "اتأجلت، أو اترفضت. لو كان في عمود واحد اسمه «آخر جرعة» على "
             "الأمر، السؤال «هو مستحق دلوقتي؟» كان هيتجاوب، والسؤال «حصل إيه "
             "الساعة اتنين؟» كان هيترد عليه بجرعة النهاردة عن كل يوم في "
             "الإقامة — وده بالظبط سؤال التحقيق في خطأ دوائي.",
             "<b>The order and the dose are two different things.</b> The "
             "doctor writes a standing order \u2014 the drug, the dose, how "
             "many hours apart \u2014 and nursing records every dose: given, "
             "held, or refused. A single \u201clast given\u201d column on "
             "the order would answer \u201cis it due?\u201d and would answer "
             "\u201cwhat happened at two o\u2019clock?\u201d with "
             "tonight\u2019s answer for every night of the stay, which is "
             "exactly what a drug-error inquiry asks."),
            ("<b>مفيش جرعات متجدولة قدام.</b> «مستحق» بيتحسب من الأمر ومن آخر "
             "جرعة، زي الملاحظة المتأخرة بالظبط. جدول جرعات جاية لازم يفضل "
             "متماشي مع أمر اتغيّر نص الليل، وأول حاجة بيعملها لما يفرق إنه "
             "يقول إن طفل اداله حاجة ما اتعطتلوش.",
             "<b>Nothing is scheduled ahead.</b> Due-ness is worked out from "
             "the order and the last dose, exactly the way a late observation "
             "is. A table of future doses has to be kept in step with an "
             "order that changed at midnight, and the first thing it does "
             "when it drifts is claim a child was given something they were "
             "not."),
            ("<b>التأجيل قرار، والصمت مش قرار.</b> جرعة اتأجلت بتحرّك الساعة "
             "زي اللي اتعطت بالظبط — حد وقف عند السرير وقرر. اللي مينفعش "
             "يحصل هو جرعة محدش كتب عنها حاجة، وده بالظبط اللي اللوحة "
             "اتعملت علشانه. وعلشان كده <b>التأجيل لازم يكون معاه سبب</b>: "
             "تأجيل من غير سبب شكله زي جرعة حد نسيها، والاتنين بيسكّتوا "
             "اللوحة.",
             "<b>A hold is a decision; silence is not.</b> A held dose moves "
             "the clock exactly as a given one does \u2014 somebody stood at "
             "the bed and decided. What must not exist is a dose nobody wrote "
             "anything about, which is the whole reason the board exists. "
             "That is why <b>a hold needs a reason</b>: one without it looks "
             "exactly like a dose somebody forgot, and both silence the "
             "board."),
            ("<b>الكتابة والإعطاء صلاحيتين مختلفتين.</b> «كتابة أوامر الدواء» "
             "صلاحية لوحدها — أقدم قاعدة أمان في أي قسم داخلي: اللي ماسك "
             "السرنجة مش هو اللي قرر اللي جواها. التمريض بياخد القسم ودورة "
             "الدواء وما بياخدش الصلاحية دي.",
             "<b>Writing and giving are two permissions.</b> "
             "\u201cWrite drug orders\u201d is a capability of its own "
             "\u2014 the oldest safety rule on a ward: whoever holds the "
             "syringe is not the one who decided what is in it. Nursing gets "
             "the ward and the drug round and not this one."),
            ("<b>والجرعة اللي اتعطت بتتحاسب وبتتخصم من المخزن.</b> الأمر "
             "بيتربط بصنف من المخزن (والكمية: أمبولة ولا أمبولتين)، وكل جرعة "
             "<b>اتعطت</b> بتتحط على فاتورة الإقامة وبتخرج من الرف. المتأجلة "
             "والمرفوضة ما بتحاسبش وما بتخصمش — محدش اداله حاجة. والأمر اللي "
             "مش مربوط بصنف بيشتغل زي ما هو من غير ما يلمس لا فلوس ولا مخزن، "
             "فالعيادة اللي ماسكة أدوية القسم بالورق ما اتغيّرش عندها حاجة.",
             "<b>And a dose that was given is charged and comes off the "
             "shelf.</b> The order is pointed at a store item (and how many "
             "units make a dose \u2014 one ampoule or two), and every "
             "<b>given</b> dose lands on the stay\u2019s invoice and leaves "
             "the store. Held and refused doses charge nothing and deduct "
             "nothing: nobody was given anything. An order with no item "
             "behind it works exactly as before and touches neither money nor "
             "stock, so a clinic that keeps its ward drugs on paper is "
             "untouched."),
            ("<b>والجرعة عمرها ما بتترفض عشان المخزن باين فاضي.</b> القسم "
             "ادّى الدوا؛ ده حصل. برنامج بيرفض يسجّله لأن عدّته بتقول إن الرف "
             "فاضي بيكون بدّل حقيقة بحاجة مرتبة. الحركة بتتسجّل والمخزون "
             "بيسمح له ينزل تحت الصفر — ده فرق للمخزن يراجعه، مش جرعة "
             "تضيع.",
             "<b>And a dose is never refused because the shelf looks "
             "empty.</b> The ward gave the drug; that happened. A program "
             "that declines to record it because its own count says the shelf "
             "is empty has replaced a true fact with a tidy one. The movement "
             "is posted and the stock is allowed to go negative \u2014 a "
             "discrepancy for the store to reconcile, not a dose to lose."),
            ("<b>وفحص الأمان مش نسخة تانية.</b> الجرعة القصوى والحساسية "
             "والتعارضات كلها <b>نفس</b> الفحص اللي شاشة الروشتة بتستعمله، "
             "وبيشوف كمان أدوية الطفل اللي من برة — الكاربامازيبين اللي حد "
             "تاني كتبه من شهور هو بالظبط النص اللي بيتعارض مع اللي هيتبدأ "
             "دلوقتي.",
             "<b>And the safety check is not a second one.</b> The dose "
             "ceilings, the allergies and the interaction pairs are the "
             "<b>same</b> check the prescription screen uses, and it sees the "
             "child\u2019s pre-existing medicines too \u2014 the "
             "carbamazepine somebody else wrote months ago is exactly the "
             "half that interacts with what is about to be started."),
        ],
    },
    {
        "key": "beds_nights",
        "module": "beds",
        "icon": "moon-stars",
        "title": ("فاتورة السرير اليومية", "The daily bed charge"),
        "lines": [
            ("<b>ليلة مش يوم — والطوارئ بالساعة.</b> الليالي بتتعد من تاريخ "
             "الدخول لتاريخ الخروج من غير يوم الخروج، وبحد أدنى ليلة واحدة: "
             "دخل الاتنين وخرج الخميس = تلات ليالي، ودخل وخرج نفس اليوم = "
             "ليلة لأن سرير اتفرش واترفع. أما الطوارئ فبالساعة: طفل قعد تلات "
             "ساعات على ترولي وراح البيت ما نامش ولا ليلة، وفاتورة ليلة عليه "
             "مش تقريب — دي فاتورة لحاجة ما حصلتش.",
             "<b>A night, not a day \u2014 and emergency by the hour.</b> "
             "Nights run from the date of admission to the date of discharge, "
             "not counting the day they leave, with a floor of one: in on "
             "Monday and out on Thursday is three nights, and in and out the "
             "same afternoon is one because a bed was made up and taken "
             "again. Emergency is different: a child on a trolley for three "
             "hours who goes home has not spent a night anywhere, and billing "
             "one is not a rounding difference \u2014 it is a bill for "
             "something that did not happen."),
            ("<b>والساعة بتتحسب لما الإقامة تخلص، مش قبل كده.</b> عدد "
             "الساعات مش معروف قبل ما الطفل يمشي، وحسابها على أقساط كان "
             "هيحط سطرين على فاتورة واحدة لزيارة واحدة. والوقت بيتقاس "
             "بالدقيقة، وأي جزء من ساعة بيتحسب ساعة — عشرين دقيقة على ترولي "
             "هي ساعة ترولي. والشاشة بتوري الساعات اللي جرت لحد دلوقتي علشان "
             "حد يقدر يقول للأهل قبل ما يوصلوا الباب.",
             "<b>And an hour is charged when the stay ends, not before.</b> "
             "How many hours it was is not known until the child leaves, and "
             "charging in instalments would put two lines on one bill for one "
             "visit. The time is counted in whole minutes and any part-hour "
             "is an hour \u2014 twenty minutes on a trolley is an hour of a "
             "trolley. The screen shows the hours run up so far, so a family "
             "can be told at the trolley rather than at the door."),
            ("<b>السعر خدمة مش رقم، وبيتحط على تلات مستويات.</b> السرير، "
             "وبعده الغرفة، وبعدهم القسم — وأقرب واحد متحط بيكسب. أغلب "
             "المستشفيات بتسعّر <b>الغرفة</b> (مفردة ومزدوجة سعرين لنفس "
             "السرير، واللي بيفرق هو الحيطان)، والحضّانات بتسعّر <b>السرير</b> "
             "لأن الصالة فيها سرير وحضّانة وكبسولة، والطوارئ بتسعّر "
             "<b>القسم</b>. وبما إنه خدمة، الخصومات وجهات التأمين ونسبة "
             "الطبيب وكود الضريبة كلهم شغّالين عليه من غير سطر زيادة.",
             "<b>The rate is a service, not a number, and it sits at three "
             "levels.</b> The bed, then the room, then the department \u2014 "
             "the nearest one set wins. Most hospitals price the <b>room</b> "
             "(a single and a double are two prices for the same bed, and "
             "what differs is the walls), the nursery prices the <b>bed</b> "
             "because one bay holds a cot, an incubator and a capsule, and "
             "emergency prices the <b>department</b>. Being a service, the "
             "discounts, the payers, the doctor\u2019s commission and the tax "
             "item code all work on it already."),
            ("<b>والسعر هو المفتاح.</b> عيادة ما حطتش سعر على أي قسم عمرها ما "
             "هيتحسب عليها ليلة ولا هتشوف الكارت ده أصلاً — زي أي مديول "
             "مقفول بالظبط.",
             "<b>And the price is the switch.</b> A clinic that has set no "
             "rate on any department is never charged for a night and never "
             "sees the card at all \u2014 exactly like a module that is off."),
            ("<b>مفيش فلوس بتتكتب من ورا حد.</b> شاشة الإقامة بتوريك الليالي "
             "اللي لسه ما اتحسبتش وحد بيدوس؛ والخروج بيحسبها لأن الخروج أصلاً "
             "قرار بيتاخد قدام فورم، وبيتقال بصوت عالي في الرسالة. مفيش "
             "تايمر بيكتب على حساب أهل الطفل بالليل.",
             "<b>No money is written behind anybody\u2019s back.</b> The stay "
             "screen shows the uncharged nights and somebody presses; the "
             "discharge charges them because a discharge is already a "
             "deliberate act with a form in front of it, and it says so in "
             "the message. There is no timer writing onto a family\u2019s "
             "account overnight."),
            ("<b>ودوسة تانية ما بتحسبش تاني.</b> كل ليلة اتحسبت ليها صف، "
             "وقاعدة البيانات نفسها بترفض ليلتين لنفس اليوم — مش شرط في "
             "الكود: اتنين بيدوسوا في نفس الثانية من شاشتين هو بالظبط إزاي "
             "أهل طفل بيتحاسبوا مرتين على يوم التلات.",
             "<b>And pressing again charges nothing twice.</b> Every charged "
             "night is a row, and the database itself refuses two for the "
             "same date \u2014 not a check in code: two people pressing in "
             "the same second on two screens is exactly how a family gets "
             "billed twice for a Tuesday."),
            ("<b>والليلة بتتحسب بالسرير اللي الطفل كان فيه آخر اليوم.</b> طفل "
             "اتنقل للعناية الساعة أربعة بعد الضهر بات في العناية، والليلة دي "
             "بفلوس العناية.",
             "<b>A night is charged at the bed they were in at the end of "
             "it.</b> A child moved up to intensive care at four in the "
             "afternoon spent that night in intensive care, and that is what "
             "the night cost."),
        ],
    },
    {
        "key": "emergency",
        "module": "emergency",
        "icon": "thermometer-half",
        "title": ("الطوارئ", "Emergency"),
        "lines": [
            ("<b>العلاج بيتفحص زي الروشتة:</b> الدوا اللي بيتكتب في الطوارئ بيعدّي على نفس فحص "
             "الحساسية والتداخلات والجرعة اللي في الروشتة والداخلي. لو الطفل عنده حساسية منه "
             "بيطلع تحذير أحمر ساعة الكتابة، وبيفضل في صفحة الحضور طول ما الأوردر قايم — "
             "تحذير مش منع، والدكتور هو اللي بيقرر. و<b>«اكتب الكشف»</b> في صفحة الحضور بيفتح "
             "زيارة الطوارئ نفسها في شاشة الكشف: الشكوى والفحص والعلامات الحيوية والتشخيص — "
             "اللي «لسه ناقص في الملف» بيطلبهم.",
             "<b>Treatment is checked like a prescription:</b> a medicine written in "
             "emergency goes through the same allergy, interaction and dose check as the "
             "prescription screen and the ward. If the child is allergic to it, a red "
             "warning shows as it is written and stays on the attendance while the order "
             "stands — a warning, not a block; the doctor decides. <b>«Write the "
             "visit»</b> on the attendance opens the emergency encounter itself on the "
             "visit screen: complaint, examination, vitals and diagnosis — what «still "
             "missing» asks for."),
            ("<b>اختبار الجلد قبل حقنة المضاد الحيوي:</b> أي مضاد حيوي متكتب عضل أو وريد في "
             "الطوارئ زرار «اتدّى» بتاعه مش بيظهر غير بعد ما الممرضة تكتب نتيجة اختبار الجلد. "
             "سلبي — الحقنة تتدّى. إيجابي — ما تتدّاش، وبتتكتب في حساسية الطفل لوحدها، والفحص "
             "بيحذّر منها بعد كده. المستشفى اللي مش بتعمل اختبار جلد تشيله من الإعدادات. "
             "و<b>الوزن والجرعة:</b> فوق العلاج الوزن وتاريخه (أو خانة توزن الطفل دلوقتي)، "
             "وأول ما الدكتور يختار الدوا بتظهر الجرعة حسب قواعد البرنامج لوزنه بزرار "
             "«استخدمها»، والحساسية لو موجودة.",
             "<b>The skin test before an antibiotic injection:</b> an antibiotic written IM "
             "or IV in emergency shows «Give» only after the nurse writes the skin test "
             "result. Negative — it is given. Positive — it is not, it is written on the "
             "child's allergies by itself, and the check warns about it from then on. A "
             "hospital that does not skin-test switches it off in settings. <b>Weight and "
             "dose:</b> above the treatment, the weight and its date (or a box to weigh the "
             "child now); as soon as the doctor picks the drug, the dose by the program's "
             "rules for that weight shows with «Use it», and the allergy if there is one."),
            ("<b>مستويات الفرز بتاعت المستشفى:</b> من سجل الطوارئ ← «مستويات الفرز» "
             "(للمدير) المستشفى تكتب مستوياتها هي: الاسم واللون، طارئ ولا لأ، وأقصى دقايق "
             "يستنى فيها الطفل الدكتور — البرنامج ما بيحطش مقياس ولا أوقات من عنده. بعدها "
             "الفرز ضغطة على مستوى، ومعاه الحرارة والنبض والتنفس والأكسجين والوزن عند الباب "
             "بتتحفظ قراءة. قراءة برّه حدود سنّ الطفل بتعلّمه «طارئ» وتقول أنهي قراءة — "
             "وعمرها ما بتنزّل اللي الممرضة قررته. ولو الطفل عدّى دقايق مستواه ولسه الدكتور "
             "ما شافهوش بيظهر جنبه «عدّى وقته بـ … د». من غير مستويات مكتوبة الفرز بيتكتب "
             "باليد زي الأول.",
             "<b>The hospital's triage levels:</b> from the emergency register ← «Triage "
             "levels» (admin) the hospital writes its own levels: name and colour, urgent or "
             "not, and the most minutes a child waits for the doctor — the program ships no "
             "scale and no times. Triage is then one press on a level, and the temperature, "
             "pulse, breathing, oxygen and weight taken at the door are kept as a reading. A "
             "reading outside the child's age band marks them urgent and says which — it "
             "never lowers what the nurse decided. A child past their level's minutes and "
             "not yet seen shows «… min past its time». With no levels written, triage is "
             "typed by hand as before."),
            ("<b>العلامات الحيوية في صفحة الحضور:</b> كل القراءات من ساعة ما الطفل وصل — عند "
             "الباب، من اللوحة، أو من شاشة الملاحظة — في جدول واحد، كل رقم ملوّن بحدود سنّه "
             "وجنبه سهم طالع ولا نازل عن اللي قبله. وتحتها خانة «سجّل قراءة» من نفس الصفحة "
             "اللي الدكتور فاتحها.",
             "<b>Vital signs on the attendance:</b> every reading since the child arrived — "
             "at the door, from the board or the observation chart — in one table, each "
             "number coloured by the age band with an arrow for which way it moved. Below "
             "it, «Record a reading» from the same page the doctor has open."),
            ("<b>ورقة الخروج للأهل:</b> من صفحة الحضور «ورقة الخروج للأهل» — ورقة تتطبع "
             "بالعربي أو الإنجليزي فيها التشخيص من الكشف، العلاج اللي اتدّى فعلاً، حالته وهو "
             "خارج، المتابعة (اللي اتكتبت عند الخروج وتعليمات الأهل في الكشف وميعاد المتابعة)، "
             "وفي مربع أحمر «ارجعوا الطوارئ فوراً لو…» بكلام المستشفى اللي بتكتبه في "
             "الإعدادات. البرنامج ما بيكتبش علامات من عنده: لو فاضية بيتطبع مكان فاضي الدكتور "
             "يكتب فيه بإيده.",
             "<b>The family's discharge paper:</b> «Family discharge paper» on the attendance "
             "prints, in Arabic or English, the diagnosis from the encounter, the treatment "
             "actually given, the condition on leaving, the follow-up (written at departure, "
             "the family instructions on the encounter and the follow-up date), and in a red "
             "box «Come back to emergency at once if…» in the hospital's own words, written "
             "in settings. The program writes no signs of its own: left empty, a blank space "
             "is printed for the doctor to write by hand."),
            ("<b>ورقة كشف الطوارئ (للملف):</b> من صفحة الحضور ← «المزيد» ← «ورقة كشف الطوارئ» — "
             "ورقة A4 بترتيب ورقة الطوارئ المعروفة: الطفل والبارتيشن اللي قعد فيه ووقت الوصول والخروج، الحرارة والوزن "
             "والطول اللي اتاخدوا في الحضور ده بس (سجّل الطول جنب الوزن)، التاريخ المرضي "
             "والحساسية والأمراض المزمنة، الفحص، التشخيص المبدئي جنب الفحوصات ونتايجها، كل أمر "
             "علاج بوقت كتابته واسم اللي كتبه ووقت إعطائه واسم اللي ادّاه، المآل، وأمر الخروج "
             "باسم الطبيب المعالج. عند «خرج» لو المآل «اتحجز» اختار فين (PICU · NICU · داخلي · "
             "تدخّل جراحي)، ولو اللي بيقفل الحضور مش دكتور يختار الدكتور اللي أمر بالخروج. "
             "اللي مش متسجّل بيتطبع سطور فاضية للقلم — البرنامج ما بيكتبش حاجة من عنده.",
             "<b>ER examination sheet (for the file):</b> on the attendance, More → «ER "
             "examination sheet» — one A4 page in the order of the familiar ER form: the child, "
             "the partition they sat in («Portion no.»), the arrival and discharge times, the temperature, weight and height taken "
             "during this attendance only (record the height beside the weight), the history, "
             "allergies and chronic illness, the examination, the provisional diagnosis beside "
             "the investigations and their results, every drug order with when it was written "
             "and by whom and when it was given and by whom, the disposition, and the discharge "
             "order in the treating doctor's name. On «Departed», when the disposition is "
             "«Admitted», choose where (PICU · NICU · inpatient · surgical intervention); when "
             "whoever closes it is not a doctor, choose the doctor who ordered the discharge. "
             "What is not recorded prints as blank lines for a pen — the program writes "
             "nothing of its own."),
            ("<b>البارتيشنات ورقم الطابور:</b> فوق شاشة الطوارئ البارتيشنات اللي "
             "اتبنت في إعداد الأسرّة — مين فيها (محجوز أو جلسة) وكام فاضي. الطفل "
             "اللي مستني مكان ليه <b>رقم في الطابور</b>: العاجل الأول، بعده اللي "
             "لسه ما اتفرزش، وبعدين الباقي باللي وصل الأول. لو فيه بارتيشن فاضي، "
             "اللي عليه الدور بينوّر وجنبه «دخّله»؛ ولو مفيش، الشاشة بتقول "
             "«الطوارئ مليانة — كام في الطابور». الطفل اللي في بارتيشن لجلسة "
             "بيخلّيه مشغول في كل البرنامج (محدّش يحجز عليه)، و«خلّص — فضّى "
             "البارتيشن» لما الجلسة تخلص والطفل لسه في القسم. البارتيشن بيبان "
             "باسمه («بارتشن 2») في الشاشة وفي قايمة «دخّله»، وعدد الأماكن مكتوب "
             "في الإعدادات ← العيادة وجنبه «غيّر العدد».",
             "<b>Partitions and the queue number:</b> the top of the emergency "
             "screen shows the partitions built in the bed setup — who is in "
             "each (admitted or in a session) and how many are free. A child "
             "waiting for a place has a <b>queue number</b>: urgent first, then "
             "not yet triaged, then everybody else by who arrived first. When a "
             "partition is free, the child whose turn it is lights up with "
             "«Seat» beside them; when none is, the screen says «Emergency is "
             "full — N in the queue». A child seated for a session makes the "
             "partition taken everywhere in the program, and «Done — free the "
             "partition» frees it when the session is over and the child is "
             "still in the department. A partition shows by its own name "
             "(«Partition 2») on the screen and in the «Seat» list, and the "
             "number of places is in Settings → Clinic with «Change the number»."),
            ("<b>«علاج بس في الطوارئ» من شاشة الكشف:</b> طبيب العيادة بيدوس "
             "بلاطة «تحويل للطوارئ» ويختار «علاج بس» واللي يتعمل (جلسة تنفس، "
             "حقنة، غيار) والتفاصيل. الطفل بيظهر هنا تحت «في القسم من غير سرير» "
             "بعلامة «تنفيذ علاج»، والأمر مكتوب باسم الطبيب جاهز للتمريض يدوس "
             "«اتدّى». الفرز والحساب هنا زي أي طفل، والجلسة مش بتتحسب على "
             "فاتورة الكشف. ولحد ما حد هنا يلمس الطفل، الطبيب يقدر يرجع في "
             "التحويل.",
             "<b>«Treatment only in emergency» from the visit screen:</b> the "
             "clinic doctor presses the «Refer to emergency» tile, chooses "
             "«treatment only» and what to give (a nebuliser session, an "
             "injection, a dressing) with the details. The child shows here "
             "under «In the department without a bed», marked for treatment, "
             "with the order in the doctor's name ready for the nurse to mark "
             "«given». Triage and payment are here as for any child, and the "
             "session is not charged on the visit's bill. Until somebody here "
             "touches the child, the doctor can take the referral back."),
            ("<b>«ادفع الأول وبعدين يتنفذ»</b> (من الإعدادات ← السياسات، مقفول "
             "افتراضياً): للحالة اللي اتفرزت <b>غير عاجلة</b> بس — الطبيب بيكتب "
             "عادي، والإعطاء والعمل مستنيين الخزنة لحد «اتدفع — يكمل». الحالة "
             "العاجلة أو اللي لسه ما اتفرزتش <b>عمرها ما بتستنى</b>، وإعادة الفرز "
             "عاجل بتشيل الانتظار فوراً (قرار 1063 لسنة 2014). «الحالات الحرجة — "
             "أول 48 ساعة» من سجل الطوارئ: الحالات العاجلة واللي اتحاسب عليه في "
             "أول 48 ساعة للمطالبة بيه.",
             "<b>«Pay first, then it is done»</b> (Settings → Policies, off by "
             "default): only for a child triaged <b>non-urgent</b> — the doctor "
             "writes as always, and giving and doing wait for the desk's «Paid — "
             "go ahead». An urgent or not-yet-triaged child <b>never waits</b>, "
             "and re-triaging urgent lifts the wait at once (decree 1063 of "
             "2014). «Urgent cases — first 48 hours» from the register: the "
             "urgent attendances and what their first 48 hours were billed, to "
             "be claimed."),
            ("<b>الشاشة بتجاوب على سؤال واحد: مين الأول.</b> لوحة الأسرّة "
             "بترسم المكان وبتقول مين فيه؛ الطوارئ بتتقرا بالعكس — الأسوأ "
             "فوق. والترتيب أربع حاجات بالترتيب ده: طفل محدش قاسه من ساعة ما "
             "دخل، بعدين اللي جولته اتأخرت، بعدين اللي آخر قراءة ليه البرنامج "
             "قراها «حالة تستاهل تتشاف دلوقتي»، وبعدين الباقي الأطول انتظارًا "
             "الأول.",
             "<b>The screen answers one question: who first.</b> The bed "
             "board draws the place and says who is in it; emergency is read "
             "the other way round \u2014 worst at the top. The order is four "
             "things: a child nobody has measured since they arrived, then "
             "one whose rounds are overdue, then one whose last reading the "
             "program reads as urgent, then everybody else, longest wait "
             "first."),
            ("<b>مفيش فرز جديد هنا.</b> الحرارة والأكسجين بيتقروا بنفس "
             "الجداول اللي شاشة الكشف ومحطة التمريض بيستعملوها. لو الشاشة دي "
             "عملت جدول خاص بيها، الطفل يبقى أحمر في مكان وأخضر في مكان "
             "والاتنين «مظبوطين».",
             "<b>No second triage.</b> Temperature and saturation are read by "
             "the same tables the consultation screen and the nursing station "
             "use. A department with its own thresholds would make a child "
             "red on one screen and green on another, each individually "
             "correct."),
            ("<b>الإقامة بتنتهي بقرار مش بمرور الوقت.</b> خروج، أو تحويل "
             "لمستشفى تانية، أو <b>تنويم</b> — والتنويم <em>نقل لسرير</em> مش "
             "خروج ودخول تاني: الطفل ما خرجش، والإقامة بتفضل واحدة على نفس "
             "الحتة من الرعاية.",
             "<b>A stay ends in a decision, not in time passing.</b> Home, a "
             "transfer to another hospital, or <b>admission</b> \u2014 and "
             "admission is a <em>move to a bed</em>, not a discharge followed "
             "by a new stay: the child did not leave, and one piece of care "
             "stays one stay."),
            ("<b>لازم يكون فيه قسم متبني.</b> القسم بيتعمل من إعداد الأسرّة: "
             "قسم نوعه طوارئ، وبارتشنات، وسرير في كل بارتشن. والشاشة بتقول "
             "كده صراحة لو لسه مفيش، مش بتفضل فاضية.",
             "<b>A unit has to exist first.</b> It is built from the bed "
             "setup: a unit of kind emergency, its partitions, and a bed in "
             "each. The screen says so plainly when there is none rather than "
             "sitting empty."),
        ],
    },
    {
        "key": "nicu",
        "module": "nicu",
        "icon": "moisture",
        "title": ("الحضّانات", "The incubators"),
        "lines": [
            ("<b>والحضّانة معاها عيادة المتابعة.</b> لما تعلّم «الحضّانات» في "
             "تجهيز المنشأة، النمو والتطعيمات والمخزن واللوحات بيتعلّموا معاها: "
             "منحنى Fenton والعمر المصحّح وزيادة الوزن بيتكتبوا جوّه، وجرعات "
             "الولادة بتتسجّل، والطفل اللي خرج بيرجع لعيادة المتابعة بنفس ملفه. "
             "نسخة اتجهزت قبل كده بتفضل على اللي حفظته.",
             "<b>And the NICU comes with its follow-up clinic.</b> Ticking "
             "\u00abincubators\u00bb in the facility setup now ticks growth, "
             "vaccinations, stock and the panels with it: the Fenton chart, "
             "corrected age and weight gain are written inside, the birth doses "
             "are recorded, and the baby who goes home comes back to the "
             "follow-up clinic with the same record. A copy already set up keeps "
             "what it saved."),
            ("<b>نتيجة Apgar (مراجعة الحضّانة، ١٢ ديسمبر):</b> سجل واحد للطفل "
             "بالدقيقة (١ و٥ و١٠ و١٥ و٢٠)، بيتفتح من «نتيجة Apgar» في تعديل "
             "بيانات الطفل، ومن كارت لوح حديثي الولادة، ومن شارة Apgar على "
             "لوحة الحضّانات. الطبيب بيعلّم البنود الخمسة (القلب، التنفس، توتر "
             "العضلات، الاستجابة، اللون — جدول ١٩٥٣) والبرنامج بيجمعها، أو "
             "بيكتب المجموع لوحده لو الورقة كاتباه كده؛ أربعة بنود من خمسة "
             "مش بتتحفظ. فيه علامة «اتدّت أثناء الإنعاش» جنب الرقم (AAP/ACOG "
             "٢٠١٥)، وعلى اللوحة بتظهر نجمة. <b>البرنامج بيعرض الأرقام بس</b>: "
             "مفيش تصنيف ولا لون ولا تنبيه.",
             "<b>Apgar score (NICU review, 12 Dec):</b> one record per baby by "
             "minute (1, 5, 10, 15, 20), opened from «Apgar score» on the "
             "child's edit page, from the newborn panel's card and from the "
             "Apgar badge on the incubators' board. The doctor ticks the five "
             "signs (heart rate, breathing, tone, reflex, colour — the 1953 "
             "table) and the program adds them up, or types the total alone "
             "when the paper only gives that; four signs of five are not "
             "saved. A «given during resuscitation» mark sits beside the number "
             "(AAP/ACOG 2015) and shows as a star on the board. <b>The program "
             "shows numbers only</b>: no band, no colour, no alert."),
            ("<b>رعاية الكنغر (مراجعة الحضّانة، ١٢ ديسمبر):</b> في صفحة إقامة الطفل "
             "كارت «رعاية الكنغر»: الممرضة بتختار مين شايل الطفل (الأم، الأب، حد "
             "تاني) وتدوس «بدأت» ولما يرجع «خلصت»؛ ولو الجلسة خلصت ومحدش سجّلها "
             "بتتكتب بعدين بوقتين. الدقايق بتتجمع لكل يوم من أيام العيادة، والجلسة "
             "اللي عدّت نص الليل بتتقسم على اليومين. لوحة الحضّانات بتقول «كنغر "
             "دلوقتي» و«كنغر النهارده ساعات:دقايق». <b>مفيش هدف من البرنامج</b>: "
             "عدد الساعات المطلوب سياسة القسم.",
             "<b>Kangaroo care (NICU review, 12 Dec):</b> the stay page has a "
             "«Kangaroo care» card: the nurse picks who holds the baby (mother, "
             "father, another family member), presses «Started», and «Ended» when "
             "the baby comes back; a session nobody recorded live is written "
             "afterwards with both times. Minutes add up per day of the clinic's "
             "calendar, and a session past midnight is split across both days. "
             "The incubators' board shows «Kangaroo now» and «Kangaroo today "
             "h:mm». <b>No target from the program</b>: the hours aimed for are "
             "the unit's policy."),
            ("<b>التغذية الوريدية (TPN، خطة TPN_PLAN ت-١):</b> كارت في تبويب "
             "«العلاج» في صفحة الإقامة. الطبيب بيكتب الأرقام لكل كيلو (السوائل، "
             "GIR، الأحماض الأمينية، الدهون وتركيزها، الأملاح، والساعات)، "
             "والبرنامج بيحسب حجم المحلول والدهون ومعدل كل واحد بالمل/ساعة "
             "وتركيز الدكستروز والأحماض الأمينية وسعرات غير البروتين — حساب بس، "
             "من غير أهداف ولا حدود. الصيدلي بيراجع الطلب ويحضّره من شاشة "
             "«التغذية الوريدية — الصيدلية» (باب من مراجعة الأدوية في الأقسام)، "
             "واللي كتب الطلب ما يراجعهوش. <b>التمريض ما يقدرش يعلّق الكيس قبل "
             "ما الصيدلية تحضّره</b>، ولا بعد معاد صلاحيته. أي تعديل = طلب جديد "
             "والقديم بيتوقف.",
             "<b>Parenteral nutrition (TPN, TPN_PLAN step 1):</b> a card in the "
             "stay's «Treatment» tab. The doctor writes the amounts per kilo "
             "(fluid, GIR, amino acids, lipid and its strength, electrolytes, "
             "hours); the program works out the aqueous and lipid volumes and "
             "their mL/h, the dextrose and amino-acid concentrations and the "
             "non-protein energy — arithmetic only, no targets or limits. The "
             "pharmacist verifies and prepares it on «Parenteral nutrition — "
             "pharmacy» (a door from the ward pharmacy board); whoever wrote it "
             "cannot verify it. <b>Nursing cannot hang the bag before the "
             "pharmacy prepares it</b>, nor after its use-by time. Any change is "
             "a new order and the old one stops."),
            ("<b>نفس شاشة الطوارئ، بإيقاع تاني وأربع حقايق زيادة.</b> عمر "
             "الطفل بالساعات، سن الحمل عند الولادة، الوزن مقارنة بوزن "
             "الولادة، وآخر بيليروبين فين من حد الطفل ده هو نفسه.",
             "<b>The same screen as emergency, at a different tempo and with "
             "four extra facts.</b> Hours of life, gestation at birth, weight "
             "against birth weight, and where the last bilirubin sits against "
             "<em>this baby's own</em> threshold."),
            ("<b>ولا واحدة من الأربعة جديدة.</b> الساعات وسن الحمل موجودين "
             "على ملف الطفل من زمان، والوزن هو منحنى النمو نفسه، والمقارنة هي "
             "حاسبة الصفراء اللي موجودة ومقفولة لحد ما طبيب يوافق على الجدول. "
             "اللي كان ناقص هو الوصل: الممرضة كانت بتقرا الرقم من شاشة المعمل "
             "وتعمل المقارنة في دماغها — على الحسبة الوحيدة اللي البرنامج "
             "اتعمل فيها عشان محدش يعملها في دماغه.",
             "<b>None of the four is new.</b> Hours and gestation have been "
             "on the child's file for a long time, the weight is the growth "
             "curve itself, and the comparison is the jaundice calculator "
             "\u2014 which exists and stays shut until a clinician accepts "
             "the table. What was missing is the join: a nurse read the "
             "number off the lab screen and did the comparison in their head, "
             "on the one calculation this program built so that nobody would "
             "have to."),
            ("<b>القراءة بتتحسب بساعة سحب العينة مش بدلوقتي.</b> في الأيام "
             "الأولى المنحنى بيتحرك بسرعة كفاية إن ساعات قليلة تعدّيه، فبيليروبين "
             "اتسحب الصبح بيتقارن بعمر الطفل وقتها.",
             "<b>The reading is judged at the hour the blood was drawn.</b> "
             "In the first days the curve moves fast enough that a few hours "
             "crosses it, so a bilirubin drawn this morning is compared "
             "against the baby's age at that moment."),
            ("<b>السرير هنا تلات أنواع.</b> سرير، وحضّانة، وكبسولة نقل. "
             "والكبسولة بتتحرك والإقامة بتفضل مفتوحة — الطفل نزل أشعة، ما "
             "خرجش من القسم.",
             "<b>Three kinds of bed here.</b> A cot, an incubator and a "
             "transport capsule. The capsule moves with the stay still open "
             "\u2014 the baby went down for an X-ray, they did not leave the "
             "unit."),
        ],
    },
    {
        "key": "ward",
        "module": "ward",
        "icon": "buildings",
        "title": ("الداخلي", "The wards"),
        "lines": [
            ("<b>القسم الداخلي بيتقرا بالأيام مش بالدقايق.</b> الطفل في سرير "
             "رقم أربعة مش رايح حتة قبل الخميس، والسؤال مش «مين الأول» — "
             "دول سؤالين تانيين: <b>مين محدش عمله راوند النهاردة</b>، "
             "و<b>مين متوقّع يخرج</b>.",
             "<b>A ward is read in days, not in minutes.</b> The child in bed "
             "four is not going anywhere before Thursday, and the question is "
             "not \u201cwho first\u201d \u2014 it is two others: <b>who has "
             "nobody been round to this morning</b>, and <b>who are we "
             "expecting to send home</b>."),
            ("<b>الراوند دوسة واحدة.</b> بيتحسّن، زي ما هو، بيسوء — والتلاتة "
             "أزرار. اللي بعد كده كله اختياري وراء «تفاصيل زيادة»: الحالة "
             "النهاردة، والخطة، وتاريخ الخروج المتوقّع. الطبيب واقف عند سرير "
             "وقدامه تمنية، فاللي بيتطلب منه يكتبه هو اللي مش موجود في البرنامج "
             "أصلاً.",
             "<b>A round is one press.</b> Improving, unchanged, worse \u2014 "
             "three buttons. Everything after that is optional and behind "
             "\u201cmore\u201d: how they are, the plan, and when we expect "
             "them home. The doctor is standing at a bed with eight more to "
             "see, so the only thing asked of them is the part the program "
             "does not already hold."),
            ("<b>والراوند الفاضي مرفوض.</b> صف من غير حالة كان هيقفل تنبيه "
             "«محدش شافه النهاردة» من غير ما حد يقرّب من الطفل — نفس القاعدة "
             "بالظبط اللي بترفض قراءة ملاحظات فاضية، ولنفس السبب.",
             "<b>And a blank round is refused.</b> A row with no trend on it "
             "would clear \u201cnobody has been round today\u201d without "
             "anybody having gone near the child \u2014 the same rule that "
             "refuses an empty observation, for the same reason."),
            ("<b>تاريخ الخروج المتوقّع بيتكتب على الراوند مش على الإقامة.</b> "
             "لأن اللي بيتغيّر بيحكي: «قلنا الخميس يوم الاتنين، وقلنا السبت "
             "يوم الأربعا» ده تاريخ الحالة، وعمود واحد على الإقامة كان هيمسح "
             "الإجابة القديمة كل مرة.",
             "<b>The expected discharge is written on the round, not on the "
             "stay.</b> What changed is the story: \u201cwe said Thursday on "
             "Monday and Saturday on Wednesday\u201d is the history, and a "
             "single column on the stay would have overwritten the earlier "
             "answer every time."),
            ("<b>لازم يكون فيه قسم متبني.</b> القسم بيتعمل من إعداد الأسرّة: "
             "قسم نوعه داخلي، وغرف، وسرير أو أكتر في كل غرفة.",
             "<b>A unit has to exist first.</b> It is built from the bed "
             "setup: a unit of kind ward, its rooms, and a bed or more in "
             "each."),
        ],
    },
    {
        "key": "icu",
        "module": "icu",
        "icon": "heart-pulse",
        "title": ("العناية المركزة", "Intensive care"),
        "lines": [
            ("<b>نفس شاشة الداخلي، بتتقرا أربع مرات أكتر.</b> اللي بيفرق هو "
             "كل قد إيه حد بيبص: طلب ملاحظات كل ساعة بدل راوند الصبح، وطفل "
             "آخر قراءة ليه البرنامج قراها «تستاهل تتشاف دلوقتي» بيبقى الحالة "
             "العادية هنا مش الاستثناء.",
             "<b>The ward screen, read four times as often.</b> What differs "
             "is how often somebody looks: an hourly observation order "
             "instead of a morning round, and a child whose last reading the "
             "program calls urgent is the normal case here rather than the "
             "alarm."),
            ("<b>ولا واحدة من الفروق دي في الكود.</b> المدة على طلب الملاحظات "
             "بتاع الطفل، اللي الطبيب كتبه؛ والحدود هي نسخة العيادة الوحيدة في "
             "<b>red_flags</b> و<b>vital_bands</b>. قسم بيحكم على حرارة بقاعدة "
             "خاصة بيه كان هيخلّي الطفل أحمر في شاشة وأخضر في شاشة والاتنين "
             "«مظبوطين».",
             "<b>None of those differences is in code.</b> The interval is on "
             "the child\u2019s own observation order, written by the doctor "
             "who admitted them; the thresholds are the clinic\u2019s single "
             "copy in <b>red_flags</b> and <b>vital_bands</b>. A department "
             "judging a temperature by its own rule would make a child red on "
             "one screen and green on another, each individually correct."),
            ("<b>العزل حيّز مش سرير.</b> صالة العناية فيها الأسرّة، والعزل "
             "بارتشن أو اتنين متعلّمين عزل في إعداد الأسرّة — وسؤال «فيه مكان "
             "عزل فاضي؟» بيتسأل وقت ما حالة معدية بتدخل، مش وقت الفراغ.",
             "<b>Isolation is a space, not a bed.</b> The bay holds the beds, "
             "and isolation is one or two partitions marked as such in the bed "
             "setup \u2014 and \u201cis there an isolation space free?\u201d "
             "is asked at the moment an infectious child is coming in, which "
             "is never a quiet moment."),
        ],
    },
    {
        # Opt-in like every department above it, and not part of `beds`: a
        # theatre is a schedule rather than a place a child sleeps, and a
        # hospital that admits children and operates on none of them must not
        # find a theatre list after an update.
        "key": "theatres",
        "module": "theatres",
        "icon": "scissors",
        "title": ("العمليات الجراحية", "Operating theatres"),
        "lines": [
            ("<b>العمليات جدول مش قسم فيه أسرّة.</b> غرفة العمليات بتتحجز، "
             "وتشتغل ساعة ونص، وتتنضف — مش مكان بينام فيه حد. فهي مش قسم في "
             "إعداد الأسرّة، والمكان اللي الطفل بيروحه بعدها سرير موجود أصلاً: "
             "الإفاقة نوع قسم من زمان، والقراءات المتكررة كل خمس دقايق هي "
             "نفسها الملاحظات.",
             "<b>Theatres are a schedule, not a department with beds.</b> An "
             "operating room is booked, used for ninety minutes and cleaned "
             "\u2014 nobody sleeps in it. So it is not a unit in the bed "
             "setup, and the place a child goes afterwards already exists: "
             "recovery has been a unit kind since the wards were built, and "
             "the five-minute readings it runs on are the observations."),
            ("<b>قايمة الفحص هي قلب الشاشة مش ورقة جنبها.</b> قايمة منظمة "
             "الصحة العالمية: تلات وقفات — قبل التخدير، وقبل أول جرح، وقبل ما "
             "الفريق يسيب الغرفة. وكل وقفة بتتوقّع من حد في لحظة، فالبرنامج "
             "يقدر يقول <b>أي وقفة ماحصلتش</b> — وده اللي بيخلّيها قايمة فحص "
             "مش بوستر.",
             "<b>The checklist is the screen, not a poster beside it.</b> The "
             "WHO checklist has three stops: before anaesthesia, before the "
             "first cut, and before the team leaves the room. Each is signed "
             "by somebody at a moment, so the program can say <b>which stop "
             "nobody made</b> \u2014 which is what makes it a checklist."),
            ("<b>حاجة واحدة بس البرنامج بيرفضها.</b> إنك تدخل الطفل الغرفة "
             "ووقفة «قبل التخدير» لسه ماتوقّعتش. أي حاجة تانية بيسجّلها زي ما "
             "حصلت: وقفة اتوقّعت وفيها بنود مش متعلّم عليها بتتخزّن بالبنود "
             "الناقصة بالاسم — لأن قايمة بتقرّب «أربعة من سبعة» لـ«تمام» "
             "بتعمل توقيع مكانش موجود، وده أسوأ من إنه مفيش قايمة أصلاً.",
             "<b>The program refuses exactly one thing.</b> Starting a case "
             "whose sign-in has not been signed. Everything else it records "
             "as it happened: a stop signed with items unticked is stored "
             "with the unticked ones named \u2014 because a checklist that "
             "rounds \u201cfour of seven\u201d up to \u201cdone\u201d "
             "manufactures a signature, which is worse than no checklist."),
            ("<b>والخروج من الغرفة مش مرفوض لو الوقفة التالتة ناقصة.</b> "
             "لأن رفض إنك تسجّل إن العملية خلصت كان هيسيب الطفل جوّه الغرفة "
             "للأبد في كلام البرنامج نفسه. الشاشة بتقول إن الوقفة ناقصة "
             "وتفضل قايلة — فجوة باينة أحسن من رفض الناس بتلف حواليه.",
             "<b>But finishing is never refused for a missing sign-out.</b> "
             "Refusing to record that an operation ended would leave the "
             "child in theatre for ever in the program\u2019s own telling. "
             "The screen says the stop is missing and goes on saying it "
             "\u2014 a visible gap is worth more than a refusal people work "
             "around."),
            ("<b>العملية بتتحاسب زي أي خدمة، وعلى فاتورة الإقامة الواحدة.</b> "
             "بتختار ليها خدمة من قايمة أسعار العيادة، فالتأمين ونسبة الطبيب "
             "والضريبة والمستهلكات كلها بتمشي من غير أي حاجة زيادة — ونصيب "
             "الطبيب بيتقرا على <b>الجرّاح</b>، مش الطبيب المعالج. والعملية "
             "اللي محدش حطّ عليها خدمة عمرها ما بتوصل لفاتورة، والشاشة بتقول "
             "كده بصوت عالي.",
             "<b>An operation is charged as a service, on the stay\u2019s one "
             "bill.</b> You pick a service from the clinic\u2019s own price "
             "list, so the insurance, the doctor\u2019s share, the tax code "
             "and the consumables all follow with nothing added \u2014 and "
             "the share is read against the <b>surgeon</b>, not the admitting "
             "doctor. An operation nobody priced never reaches a bill, and "
             "the screen says so out loud."),
            ("<b>وحالة اليوم الواحد بتتحاسب على الديسك.</b> الطفل اللي "
             "اتعمل له عملية ومشي من غير تنويم مالوش إقامة تشيل فاتورته، "
             "فالعملية بتظهر في شاشة التحصيل زي أي حاجة تانية لسه ماتحاسبتش "
             "— وأول ما تتحصّل بتتختم بالسطر اللي دفع عنها، فما بترجعش تظهر "
             "تاني في الزيارة الجاية.",
             "<b>And a day case is charged at the desk.</b> A child operated "
             "on who went home without being admitted has no stay to carry "
             "their bill, so the operation shows up on the collection screen "
             "like anything else still unbilled \u2014 and once collected it "
             "is stamped with the line that paid for it, so it does not come "
             "back at the next visit."),
            ("<b>بابين للحجز.</b> الحالة اليومية بتتحجز من جدول العمليات "
             "نفسه؛ والطفل اللي منوّم بيتحجز من شاشة إقامته، لأن ده المكان "
             "اللي اللي بيتابعه واقف فيه. باب واحد كان هيخفي النوع التاني.",
             "<b>Two doors.</b> A day case is booked from the theatre list "
             "itself; a child already in a bed is booked from their stay "
             "screen, because that is where whoever is looking after them is "
             "standing. One door would have hidden the other kind of case."),
        ],
    },
    {
        # Opt-in: a clinic that sends its tests out has no bench, and ordering
        # from the visit screen has never depended on this module.
        "key": "labs",
        "module": "labs",
        "icon": "eyedropper",
        "title": ("المعمل", "The lab"),
        "lines": [
            ("<b>مريض جاي للمعمل بس</b>: من قايمة المعمل ← «مريض جاي للمعمل بس». طفل جاي "
             "بورقة من دكتور برّه من غير كشف عندنا: اختار الطفل، واكتب اسم الدكتور (وموبايله لو "
             "عايز تبعتله النتيجة)، وصوّر الورقة، وعلّم التحاليل. بتنزل على المعمل زي أي طلب، "
             "وصفحة الطلب بتقول «طلب د. فلان (من برّه)» والنتيجة بتتبعت له من نفس الصفحة. "
             "الطفل ده مش بيظهر في قايمة أي دكتور، والفلوس بتتحصّل في الخزنة لما العينة تتسحب.",
             "<b>A lab-only patient</b>: from the lab's list → «Lab-only patient». A child "
             "with a paper from a doctor outside and no consultation here: choose the "
             "child, write the doctor's name (and mobile, to send them the result), "
             "photograph the paper and tick the tests. They go on the rack like any "
             "order; the order page says «Asked by Dr … (outside)» and the result goes to "
             "them from the same page. The child is on no doctor's list, and the desk "
             "collects once the sample is drawn."),
            ("<b>قايمة كل قسم</b>: فوق قايمة المعمل تبويب لكل قسم فيه شغل "
             "مستني (أمراض الدم، الكيمياء، الهرمونات…) بعدده، وعلامة البرق لو فيه "
             "مستعجل. اختار قسمك والقايمة تبقى بتاعته بس — المستعجل الأول وبعده "
             "الأقدم — وبتفتح عليه المرة الجاية لحد ما تختار «كل الأقسام». "
             "والتحليل اللي لسه ما اتحطش في قسم بيظهر تحت «من غير قسم».",
             "<b>Each section's list</b>: above the lab's list, a tab for each "
             "section with work waiting (haematology, chemistry, hormones…) with "
             "its count, and the lightning mark when something is urgent. Pick "
             "your section and the list is its own — urgent first, then the "
             "oldest — and opens on it next time until you choose «All "
             "sections». A test not yet in a section shows under «No section»."),
            ("<b>العينات في الطريق</b> (في المستشفى بس، لما الحضانة أو العناية أو "
             "الطوارئ أو الداخلي أو العمليات شغالين — والعمليات معاها الإفاقة): وإنت بتعلّم «اتسحبت» اختار اتسحبت فين — "
             "البرنامج بيختار مكان الطفل لوحده. العينات اللي اتسحبت برّه المعمل "
             "بتستنى في «العينات في الطريق»: علّم على اللي رايحة وابعتها دفعة "
             "بكشف يتطبع ويمشي معاها. المعمل بيستلم بالمسح على الباب، واللي "
             "ما وصلش بيبان، وبيبقى أحمر بعد نص ساعة. وفي صفحة كل تحليل «رحلة "
             "العينة»: كل خطوة بوقتها والشخص وأخدت قد إيه، وفي «زمن النتيجة» "
             "الوقت راح فين حسب مكان السحب.",
             "<b>Samples on the way</b> (in a hospital only, when the neonatal "
             "unit, intensive care, emergency, the ward or theatres — with "
             "recovery — is on): when marking "
             "«drawn», choose where — the program picks the child's place for "
             "you. Samples drawn outside the lab wait in «Samples on the way»: "
             "tick the ones leaving and send them as a batch with a list to "
             "print and carry. The lab receives by scanning at the door; what "
             "never arrived shows, in red after half an hour. Each order has "
             "its «Sample journey» — every step, when, by whom and how long — "
             "and «Turnaround» shows where the time went by place drawn."),
            ("<b>النتيجة للأهل والدكتور المحوِّل</b> (المعمل ← الإعدادات، مقفولة "
             "لحد ما تفتحها): النتيجة اللي اتصدّق عليها بتستنى الدكتور في «نتايج "
             "مستنياك» (ليها باب من «النتايج» والجرس). «شُفتها» بيبعت للأهل على "
             "الواتساب لينك للتقرير زي ما المعمل كتبه — من غير أي تفسير — بيفتح "
             "بتاريخ ميلاد الطفل، وبيخلص بعد الأيام اللي تحددها، وبيتقفل بعد ٥ "
             "محاولات غلط. القيمة الحرجة والتحليل اللي المعمل علّمه «حساس» "
             "بيستنوا لحد ما الدكتور يكلّم الأهل ويدوس «كلّمتهم». ومن صفحة التحليل "
             "تبعت نفس اللينك للدكتور المحوِّل، وتشوف اتبعت لمين واتفتح إمتى. "
             "<b>ولو العيادة مالهاش عنوان عام</b> (البرنامج شغال على شبكة العيادة "
             "بس): التقرير بيتبعت <b>ملف</b> بيتفتح على أي موبايل — لوحده لو "
             "الواتساب الرسمي أوتوماتيك، أو تنزّله وتسحبه في الشات — والدكتور "
             "المحوِّل بياخد الأرقام في الرسالة ومعاها الملف. التقرير كروت: كل "
             "قيمة على شريط قصاد المعدل، وسهم لو برّه المعدل، والقيم اللي فاتت "
             "بدوسة، وزرار «اطبع» في اللينك والملف. وفيه بالعربي والإنجليزي "
             "بزرار «عربي | English»: بيفتح عربي للأهل وإنجليزي للدكتور المحوِّل.",
             "<b>The result to the family and the referring doctor</b> (Lab → "
             "Settings, off until you turn it on): a released result waits for "
             "the doctor in «Results waiting for you» (reached from «Results» "
             "and the bell). «Seen» sends the family a WhatsApp link to the "
             "report exactly as the lab wrote it — no interpretation — opened "
             "with the child's date of birth, ending after the days you set, and "
             "locked after 5 wrong tries. A critical value, or a test the lab "
             "marked «sensitive», waits until the doctor has called the family "
             "and pressed «Called». From the order page the same link goes to "
             "the referring doctor, and it shows who it went to and when it was "
             "opened. <b>When the clinic has no public address</b> (the program "
             "runs on the clinic's network only), the report goes as a "
             "<b>file</b> that opens on any phone — by itself on the official "
             "WhatsApp API, or downloaded and dropped into the chat — and the "
             "referring doctor gets the numbers in the message too. The report "
             "is cards: each value on a bar against its reference, an arrow when "
             "outside it, earlier values on a tap, and «Print» on the link and "
             "the file. It carries Arabic and English behind a language switch: "
             "it opens in Arabic for the family, in English for the referring "
             "doctor."),
            ("<b>التصديق الآلي:</b> من «مستني الاعتماد» ← «قواعد التصديق الآلي» المعمل بيختار "
             "التحاليل. النتيجة بتعدّي بس لو كل مكوّن رقمه جوه مدى معتمد لسن الطفل ونوعه، مفيش "
             "قيمة حرجة ولا delta، كنترول النهارده عدّى، والعينة ما اترفضتش ومفيش عليها ملحوظة. "
             "القايمة بتقول جنب كل نتيجة «عدّى القواعد» أو ليه لأ، وزرار «اعتمد كل اللي عدّى» "
             "لحد عنده صلاحية الاعتماد — بيتسجّل باسمه و«بالقواعد». البرنامج ما بيصدّقش لوحده.",
             "<b>Auto-validation:</b> from «Waiting for release» ← «Auto-validation rules» the "
             "laboratory chooses its tests. A result passes only if every analyte is a number "
             "inside a range approved for the child's age and sex, nothing is critical or "
             "delta-flagged, today's control passed, and the sample was not rejected or noted. "
             "The list says beside each result «Passes the rules» or why not, and «Release "
             "everything that passed» is for whoever may release — recorded in their name, "
             "«by the rules». The program never releases on its own."),
            ("<b>ملفات نتايج الأجهزة:</b> من شريط المعمل ← «الأجهزة وملفات النتايج»: ضيف الجهاز، "
             "واربط كل كود فيه (HGB، K…) بالمكوّن عندنا، وبعدين «اقرا ملف نتايج» (CSV أو نص، "
             "سطر لكل تحليل أو سطر لكل أنبوبة). السطر بيتكتب بس لو رقم الأنبوبة لقى طلب واحد، "
             "والكود مربوط، والمكوّن في التحليل المطلوب — وبيعدّي على نفس فحوصات المدى والحرج "
             "والدلتا ومش بيتعتمد لوحده. أي حاجة تانية بتستنى حد ومكتوب سببها: اربط الكود من "
             "السطر نفسه، أو «اكتب فوقها» لنتيجة مكتوبة قبل كده، أو «تجاهل». النتيجة المعتمدة "
             "عمرها ما بتتكتب فوقها.",
             "<b>Analyser result files:</b> from the lab bar ← «Analysers and result files»: add "
             "the analyser, link each of its codes (HGB, K…) to the analyte here, then «Read a "
             "result file» (CSV or text, a row per test or a row per tube). A line is written "
             "only when the tube's number finds one order, the code is linked and the analyte "
             "is on the ordered test — through the same range, critical and delta checks, and "
             "never released by arriving. Anything else waits for a person with its reason: "
             "link the code from the line itself, «Write over it» for a result already "
             "written, or «Dismiss». A released result is never written over."),
            ("<b>فولدر الجهاز:</b> لو الجهاز بيحط ملفاته في فولدر على شبكة المعمل، اكتب مكانه في "
             "صفحة الجهاز: البرنامج بيبص عليه كل دقيقتين ويقرا أي ملف جديد بنفس الطريقة، وبعدها "
             "بينقله لفولدر «done» جنبه — أو «failed» لو ما اتقريش ومفيش حاجة اتكتبت منه. الملف "
             "اللي لسه بيتكتب بيستنى اللفة الجاية.",
             "<b>The analyser's folder:</b> if the analyser drops its files in a folder on the "
             "lab's network, write its path on the analyser's page: the program looks every two "
             "minutes, reads any new file the same way, then moves it into a «done» folder beside "
             "it — or «failed» if it could not be read and nothing was written from it. A file "
             "still being written waits for the next look."),
            ("<b>الربط المباشر بالجهاز (ASTM أو HL7):</b> في صفحة الجهاز اختار «بيتكلّم بإيه». "
             "لو الجهاز بيكتب رسايله في فولدر، حط الفولدر وخلاص. ولو متوصّل بشبكة أو كابل، اعمل "
             "مفتاح وشغّل البرنامج الوسيط (tools/lab_listener.py) على كمبيوتر المعمل: بيكلّم "
             "الجهاز بلغته ويرد عليه، ويبعت كل نتيجة هنا، واللي ما وصلش بيحفظه ويبعته تاني. "
             "الصفحة بتقول «متوصّل» أو «الجهاز مش بيرد» أو «الوسيط مش بيرد». النتيجة بتدخل زي "
             "الملف بالظبط — مش مصدّقة، واللي ما يتعرفش بيستنى حد.",
             "<b>The live link (ASTM or HL7):</b> on the analyser's page choose what it «speaks». "
             "If it writes its messages into a folder, set the folder and that is all. If it is "
             "on the network or a cable, make a key and run the middleware "
             "(tools/lab_listener.py) on the laboratory's computer: it speaks the analyser's "
             "protocol and answers it, posts each result here, and keeps and resends what did "
             "not arrive. The page says «Connected», «the analyser does not answer» or «the "
             "middleware does not answer». A result arrives exactly as from a file — not "
             "verified, and anything unknown waits for a person."),
            ("<b>مكونات التحليل وأقسامه ومراجعه</b> (المعمل ← التحاليل): "
             "التحليل المعروف (بول، براز، صورة دم، صفراء، وظائف كبد وكلى، "
             "فيتامينات…) بيتعرض عليه مكوناته بأساميها ووحداتها من غير ولا "
             "رقم — علّم على اللي بيطلع في تقريركم واحفظ. وكل تحليل بيتحط في "
             "قسم من قايمة ثابتة زي عيلة الدوا («رتّب في أقسام»)، و«الفئة» "
             "بتاعة الدكتور زي ما هي. والمراجع بتيجي من نشرة الكيت بتاعة "
             "جهازكم: الشيت، أو باليد، أو «اقرا المراجع من نشرة الكيت» — "
             "وكلها مسودة لحد ما مدير المعمل يوافق.",
             "<b>A test's components, sections and ranges</b> (Lab → Tests): a "
             "known test (urine, stool, CBC, bilirubin, liver and kidney "
             "function, vitamins…) is offered its components by name and unit, "
             "with no figure — tick what your report prints and save. Each test "
             "goes into one section from a fixed list, like a medicine's family "
             "(«Sort into sections»); the doctor's category stays as it is. "
             "Ranges come from your analyser's kit insert: the sheet, by hand, "
             "or «Read ranges from the kit insert» — all drafts until the "
             "laboratory director approves."),
            ("<b>القيم الحرجة</b>: حدودها لكل تحليل من شاشة نطاقاته، والنتيجة "
             "اللي تعدّيها بتتعلّم لوحدها. النتيجة اللي ملهاش رقم (مزرعة إيجابية) "
             "الفني يعلّمها حرجة بسبب مكتوب. وعلى الطلب «سجّل الإبلاغ»: اتبلّغ مين، "
             "إزاي، وإمتى، وهل الطبيب كرّر القيمة. قايمة القيم الحرجة بتقول مين "
             "اتبلّغ ومين لسه.",
             "<b>Critical values</b>: each test's limits on its ranges screen, "
             "and a result past them is flagged by itself. A result with no "
             "number (a positive culture) the technician marks critical, with "
             "the reason. On the order, «record the call»: who was told, how, "
             "when, and whether the doctor read the value back. The critical "
             "list says who was told and who not yet."),
            ("<b>الطلب والقراية كانوا موجودين، والنص الناقص هو اللي المستشفى "
             "بتعيش فيه.</b> الطلب من شاشة الكشف شغّال من زمان، والنتيجة "
             "بترجع للطبيب في صندوق النتايج، والمنحنى بيترسم من الرقم. اللي "
             "مكانش ليه شاشة خالص هو النص: حد بيروح للسرير يسحب العينة، وحد "
             "تاني بيعملها.",
             "<b>The order and the reading already existed; what was missing "
             "is the middle a hospital lives in.</b> Ordering has worked from "
             "the visit screen for years, the answer reaches the doctor in "
             "the results inbox, and the curve is drawn from the number. What "
             "had no screen at all is the part between: somebody walks to the "
             "bed and draws the sample, and somebody else runs it."),
            ("<b>«محدش راح للسرير» و«العينة في الرَف» مش نفس الحاجة.</b> "
             "الأولى محتاجة حد يمشي، والتانية محتاجة وقت بس. طول ما الاتنين "
             "متسجلين «مطلوب» الشاشة مش قادرة تفرّق بينهم — والقايمة اللي "
             "مش قادرة تفرّق دي بيتم مراجعتها بالتليفون.",
             "<b>\u201cNobody has been to the bed\u201d and \u201cit is in "
             "the rack\u201d are not the same thing.</b> The first needs a "
             "person to walk; the second needs only time. While both are "
             "stored as \u201crequested\u201d the screen cannot tell them "
             "apart \u2014 and a list that cannot tell them apart is checked "
             "by phone."),
            ("<b>الرَف مقسوم قسمين، لأنهم شغلانتين.</b> عينات تتسحب، وعينات "
             "تتعمل. والترتيب من الأقدم للأحدث: الرَف بيتشتغل من تحت، "
             "والقايمة اللي بتحط طلب الدقيقة دي فوق هي اللي بتخلّي عينة "
             "الساعة تمانية لسه واقفة الساعة اتنين.",
             "<b>The rack is two lists, because they are two jobs.</b> "
             "Samples to draw, and samples to run. Oldest first, not newest: "
             "a rack is worked from the bottom, and a list that puts this "
             "minute\u2019s order on top is one where the sample taken at "
             "eight is still sitting there at two."),
            ("<b>رقم الأنبوبة بيتكتب لوحده.</b> تاريخ اليوم ورقم الطلب. "
             "سيبها فاضية والبرنامج يكتبها — لأن اللي بيتكتب لوحده هو اللي "
             "بيتكتب فعلاً على الأنبوبة الساعة تلاتة بالليل.",
             "<b>The tube label writes itself.</b> The clinic\u2019s date and "
             "the order\u2019s own number. Leave it blank and one is written "
             "\u2014 because a label nobody has to invent is a label that "
             "actually ends up on the tube at three in the morning."),
            ("<b>مفيش مكان تاني للنتيجة.</b> الرقم بيتكتب على نفس الطلب اللي "
             "بيجاوبه — نفس الصف اللي شاشة الكشف بتعرضه واللي المنحنى "
             "بيتقري منه. جدول نتايج تاني كان هيبقى نسختين من رقم واحد، "
             "والمنحنى يقرا اللي آخر شاشة كتبت فيه.",
             "<b>There is no second place for a result.</b> The number is "
             "written on the order it answers \u2014 the same row the visit "
             "screen shows and the curve is drawn from. A separate results "
             "table would have been two copies of one number, with the curve "
             "reading whichever half the last screen wrote to."),
            ("<b>والمدى المرجعي هو اللي التقرير نفسه قاله.</b> مدى الأطفال "
             "بيتحرك مع العمر ومع الجهاز، ورقم واحد متخزّن ومعروض لكل طفل "
             "ده البرنامج بيخترع حقيقة إكلينيكية — نفس القاعدة اللي جداول "
             "التطعيمات موجودة عشانها.",
             "<b>And the reference range is the one this report printed.</b> "
             "A paediatric range moves with age and with the assay, and one "
             "number stored centrally and shown for every child would be the "
             "program inventing a clinical fact \u2014 the same rule the "
             "vaccine tables exist to keep."),
            ("<b>السعر هو المفتاح.</b> كل تحليل بيتربط بخدمة من قايمة أسعار "
             "العيادة، فالتأمين والخصومات والضريبة بيمشوا عليه من غير أي حاجة "
             "زيادة. وتحليل من غير خدمة بيتطلب ويتسحب ويتعمل وعمره ما يوصل "
             "لفاتورة — وده إزاي مستشفى ما بتحاسبش على المعمل بشكل منفصل "
             "بتقول كده من غير إعداد.",
             "<b>The price is the switch.</b> Each test is tied to a service "
             "from the clinic\u2019s own price list, so the insurance, the "
             "discounts and the tax code all follow with nothing added. A "
             "test with no service is ordered, drawn, run and resulted and "
             "never reaches a bill \u2014 which is how a hospital that does "
             "not bill its lab separately says so, with no setting for it."),
            ("<b>والحساب بيبدأ من ساعة سحب العينة، مش من ساعة الطلب.</b> طلب "
             "اتكتب وبعدين حد عدل عنه ما كلّفش حاجة؛ المستشفى بتكون صرفت أول "
             "ما العينة بقت موجودة. الطفل المنوّم بيتحاسب على فاتورة إقامته، "
             "واللي جه ومشي بيتحاسب على الديسك زي أي حاجة تانية.",
             "<b>And charging starts at the draw, not at the order.</b> An "
             "order somebody wrote and thought better of costs nothing; the "
             "hospital has spent something the moment the sample exists. An "
             "admitted child\u2019s tests go on their stay\u2019s bill; an "
             "outpatient\u2019s reach the desk like everything else."),
        ],
    },
    {
        # GAHAR CSS.06 / .07 / .10 — opt-in, for the hospitals that run them.
        "key": "programs",
        "module": "programs",
        "icon": "clipboard2-heart",
        "title": ("برامج الرعاية الخاصة", "Care programmes"),
        "lines": [
            ("<b>الغسيل الكلوي والعلاج الكيماوي والتأهيل</b>: الطفل بيتسجّل في البرنامج "
             "بخطته (النوع والوصلة، البروتوكول والدورات، الأهداف)، وكل جلسة فيها التقييم "
             "قبلها واتسمح بيها ولا لأ، والمتابعة أثناءها، والمضاعفات واللي اتعمل. "
             "تثقيف الأهل بيتسجّل، والتأهيل ما بيتقفلش من غير خطة خروج.",
             "<b>Dialysis, chemotherapy and rehabilitation</b>: a child is enrolled with "
             "the plan (modality and access, protocol and cycles, goals), and each session "
             "carries the check before it and whether it was cleared, the monitoring during "
             "it, complications and the action. The family's education is recorded, and "
             "rehabilitation does not end without a discharge plan."),
            ("<b>تحاليل الفيروسات للغسيل</b> بالفترة اللي المستشفى بتحددها، والتحوّل من "
             "سلبي لإيجابي بيبان على اللوحة. البرنامج مافيهوش بروتوكول ولا فترة من عنده.",
             "<b>Dialysis viral markers</b> by the hospital's interval, and a "
             "negative-to-positive change shows on the board. The program holds no "
             "protocol and no interval of its own."),
        ],
    },
    {
        # GAHAR ICD.02 — opt-in, for a hospital with its own ambulance.
        "key": "ambulance",
        "module": "ambulance",
        "icon": "truck-front",
        "title": ("الإسعاف", "Ambulance"),
        "lines": [
            ("<b>كل مكالمة سجل</b>: اتستلمت إمتى ومن فين، والعربية والطاقم، والأربع "
             "لحظات بضغطة لكل واحدة (اتحركت، وصلت للطفل، سابت المكان، وصلت المستشفى)، "
             "واللي الطاقم لقاه وعمله في الطريق، وسلّموه لمين. الطفل اللي وصل ما بيتقفلش "
             "من غير التقييم والرعاية والتسليم.",
             "<b>Every call is a record</b>: when it came in and from where, the vehicle "
             "and crew, the four moments one press each (sent, reached the child, left "
             "the scene, arrived here), what the crew found and did on the way, and who "
             "received the child. A run that brought a child does not close without the "
             "assessment, the care and the handover."),
            ("<b>زمن الاستجابة</b> بيتقاس من المكالمة، والأهداف أرقام المستشفى — من غيرها "
             "البرنامج بيقيس وما بيحكمش. وفحص جاهزية كل عربية والناقص بإجرائه، والتدريبات.",
             "<b>Response times</b> are measured from the call, against the hospital's "
             "own targets — without them the program measures and does not judge. And "
             "each vehicle's readiness checks, what was missing and what was done, and "
             "the drills."),
        ],
    },
    {
        # GAHAR ACT.16 — opt-in, for a hospital that sees children remotely.
        "key": "telemedicine",
        "module": "telemedicine",
        "icon": "camera-video",
        "title": ("الكشف عن بُعد", "Telemedicine"),
        "lines": [
            ("<b>الطلب بالفرز</b>: الطفل ينفع يتشاف عن بُعد ولا لأ بمعايير المستشفى، "
             "واللي ما ينفعش بيتقال لأهله يعملوا إيه. و<b>ما بيبدأش</b> غير لما يتكتب "
             "اتأكدنا من هوية الطفل إزاي، والطفل فين والطبيب فين، والمنصة.",
             "<b>Requested through triage</b>: whether the child may be seen remotely, by "
             "the hospital's criteria, and what the family was told if not. It <b>does not "
             "start</b> until the identity check and where the child and the doctor are "
             "have been written, and the platform."),
            ("<b>البداية بتفتح زيارة عادية</b> على قناتها، فالكشف والتشخيص والروشتة "
             "بيتكتبوا على شاشة الزيارة المعتادة، والزيارة في ملف الطفل زي أي زيارة. "
             "والتقييم الدوري بالأرقام: اتطلب كام، كام ما ينفعش، كام احتاج ييجي، والمدة.",
             "<b>Starting opens an ordinary visit</b> on its own channel, so the "
             "examination, diagnosis and prescription are written on the usual visit "
             "screen and the visit sits in the child's file like any other. And the "
             "periodic evaluation in figures: how many asked, how many were not "
             "eligible, how many needed to come in, and how long."),
        ],
    },
    {
        # GAHAR ATH — opt-in, for a teaching hospital.
        "key": "teaching",
        "module": "teaching",
        "icon": "mortarboard",
        "title": ("التعليم والأبحاث", "Teaching and research"),
        "lines": [
            ("<b>تصدير بيانات البحث</b> (صفحة البروتوكول ← «تصدير بيانات البحث»): "
             "بيطلع بس لبروتوكول موافق عليه من اللجنة وموافقته سارية، وللباحث بتاعه "
             "أو المدير. الملف سطر لكل زيارة: كود ثابت بدل اسم الطفل، والسن بالشهور "
             "بدل تاريخ الميلاد، والتشخيص والقياسات والأدوية، ومعاه ملف بيشرح كل "
             "عمود. «المشتركين بموافقة الأهل» دايماً؛ و«مراجعة الملفات بأثر رجعي» "
             "بس لو اللجنة علّمت عليها في قرارها. مفيش اسم ولا رقم ملف ولا تليفون "
             "ولا تاريخ ولا كلام مكتوب بإيد. وكل تصدير بيتسجّل: مين وإمتى وكام طفل.",
             "<b>Research data export</b> (the protocol's page → «Research data "
             "export»): only for a protocol the committee approved, while the "
             "approval holds, and for its investigator or the administration. One "
             "row per visit: a stable code instead of the child's name, age in "
             "months instead of the date of birth, the diagnoses, measurements and "
             "medicines, with a file explaining each column. «Enrolled with "
             "consent» always; «review of past records» only when the committee "
             "ticked it in its decision. No name, file number, phone, date or "
             "handwritten text. Every export is recorded: who, when, how many "
             "children."),
            ("<b>كل متدرّب بمشرفه</b>: الطالب أو طبيب الامتياز أو النائب ما بيتسجّلش من "
             "غير المشرف اللي مسؤول عنه وحدود شغله. والتوجيه بند بند، وكل دورة بتقييمها، "
             "والتقييم بأداة واسم المقيّم — ومحدّش بيقيّم نفسه.",
             "<b>Every trainee with their supervisor</b>: a student, house officer or "
             "resident is not entered without the supervisor who answers for them and "
             "the scope they work within. The orientation item by item, each rotation "
             "with its evaluation, and each assessment with its tool and its assessor — "
             "nobody assesses themselves."),
            ("<b>ما فيش طفل في بحث</b> من غير بروتوكول وافقت عليه لجنة أخلاقيات البحث "
             "ولسه سارية، ومن غير موافقة البحث موقّعة من ولي الأمر في ملف الطفل. والأهل "
             "بيسحبوا من غير ما يقولوا ليه، وأي مشكلة سلامة بتتكتب بإمتى اتبلّغوا واللي "
             "اتعمل. والقلق اللي المتدرّبين بيرفعوه مفتوح لحد ما يتكتب اللي اتعمل.",
             "<b>No child is in a study</b> without a protocol the research ethics "
             "committee approved and that is still current, and without the guardian's "
             "signed research consent on the child's file. A family withdraws without "
             "giving a reason, and any safety issue is written with when they were told "
             "and what was done. A concern a learner raises stays open until what was "
             "done is written."),
        ],
    },
    {
        # «المعمل مديول لواحده والاشعة مديول». Opt-in like the lab, and
        # switched on once on upgrade wherever the lab was on.
        "key": "imaging",
        "module": "imaging",
        "icon": "radioactive",
        "title": ("الأشعة", "Radiology"),
        "lines": [
            ("<b>صفحة الأشعة الخاصة بيها</b>: الأشعة بتتفتح على صفحة الأشعة (مش "
             "صفحة المعمل)، وعليها التقرير — الوصف والانطباع — و<b>الجرعة والصبغة</b>: "
             "الجرعة زي ما الجهاز طلّعها (DLP / CTDIvol / DAP / mSv / وقت الفلورو)، "
             "والصبغة: اسمها وطريقتها وكميتها ورد فعل الطفل. قبل أي أشعة جديدة "
             "الصفحة بتوري اللي الطفل اتعرّض له قبل كده، ورد الفعل السابق للصبغة "
             "بالأحمر، وملف الطفل بيجمّع الجرعات (كل مقياس لوحده — ما بيتجمعوش "
             "على بعض). الحد المرجعي لكل أشعة المستشفى بتحطّه في قايمة التحاليل "
             "والأشعات، واللي فوقه بيظهر الأول في «مراجعة الجرعات والصبغة».",
             "<b>Radiology's own page</b>: a scan opens on radiology's page (not "
             "the lab's), with the report — findings and impression — and the "
             "<b>dose and contrast</b>: the dose as the machine reported it "
             "(DLP / CTDIvol / DAP / mSv / fluoroscopy time), and the contrast's "
             "name, route, amount and the child's reaction. Before any new scan "
             "the page shows what the child had before, and an earlier contrast "
             "reaction in red; the child's file adds the doses up (each measure "
             "on its own — never summed together). The hospital sets each scan's "
             "reference level in the tests list, and scans above it come first "
             "in «Dose and contrast review»."),
            ("<b>الأشعة مديول لوحدها، مش جزء من المعمل.</b> الأشعة العادية "
             "والبانوراما والمقطعية والرنين بتتعمل وبيتكتب تقريرها في غرفة "
             "الأشعة، ومش كل مكان فيه معمل فيه أشعة. أي عيادة كان المعمل "
             "شغّال عندها، الأشعة اشتغلت عندها لوحدها مع التحديث.",
             "<b>Radiology is its own module, not part of the lab.</b> Films, "
             "panoramic, CT and MRI are taken and reported in the X-ray room, "
             "and not every place with a lab has one. Wherever the lab was on, "
             "radiology was switched on with the update."),
            ("<b>القايمة شغلانتين: لسه ماتعملتش، واتعملت ومستنية تقرير.</b> "
             "«اتعملت» بتسجّل وقت الأشعة نفسها — مفيش رقم عينة على أشعة. "
             "والتقرير بيتكتب على شاشة الطلب، ويرجع للطبيب في صندوق النتايج.",
             "<b>The list is two jobs: not done yet, and done and awaiting a "
             "report.</b> «Done» records when the film was taken — a film has "
             "no sample number. The report is written on the order screen and "
             "reaches the doctor in the results inbox."),
            ("<b>«جملك المعتادة مع الفحص ده»:</b> فوق خانات التقرير في صفحة الفحص، الجمل اللي "
             "بتكتبها في أغلب تقاريرك لنفس نوع الفحص (10 تقارير و60%، والباهت من 30%)، للنتيجة "
             "وللانطباع كل واحدة لوحدها — من التقارير المكتوبة في البرنامج بس (الـ PDF مفيهوش "
             "كلام يتعدّ). ضغطة بتحط الجملة في خانتها، والتقرير ما بيتحفظش غير بـ«حفظ». «×» "
             "ما تظهرش تاني.",
             "<b>«Your usual sentences with this study»:</b> above the report boxes on the scan's "
             "page, the sentences you write in most of your reports of the same kind of study (10 "
             "reports and 60%, faded from 30%), findings and impression apart — counted from "
             "reports written in the program only (a PDF has no text to count). A press puts the "
             "sentence in its box, and the report is saved only by «Save». «×» never again."),
            ("<b>«عادتك» في خطة التأهيل (وتعديل السلوك جواها):</b> خطة التأهيل بقى فيها خانتين "
             "اختياريتين: التشخيص (كود) وعدد الجلسات المخطط. لما تكتب التشخيص بيظهر تحته الأهداف "
             "اللي بتكتبها عادةً معاه وعدد الجلسات المعتاد (أو زملاءك من غير أسماء). ضغطة على "
             "هدف بتحطه في الخطة، وعلى العدد بيتكتب في خانته — ومفيش حاجة بتتحفظ غير لما تبعت.",
             "<b>«Your habit» in a rehabilitation plan (behaviour therapy within it):</b> the plan "
             "now has two optional boxes: the diagnosis (a code) and the planned sessions. Once the "
             "diagnosis is typed, the goals you usually write with it and your usual number of "
             "sessions appear under it (or your colleagues', no names). A press puts a goal in the "
             "plan or the number in its box — nothing is saved until you send it."),
            ("<b>الإيكو والسونار ورسم القلب ورسم المخ وقياس التنفس مش هنا.</b> "
             "دول دراسات أجهزة بتتعمل في أي عيادة وجنب أي سرير، وليهم شاشة "
             "«الفحوصات التشخيصية» جنب الكشف، بالحجز وقالب كل جهاز.",
             "<b>Echo, ultrasound, ECG, EEG and spirometry are not here.</b> "
             "They are device studies, done in any clinic and at any bedside, "
             "with their own «Diagnostic studies» board beside the visit — "
             "bookings and each device's template."),
            ("<b>الإيكو بيكمّل لوح القلب، مش نسخة تانية منه.</b> قالب جهاز الإيكو فيه "
             "قياسات الفتحات (قطر الفتحة، اتجاه الشنت، Qp:Qs، فرق الضغط، الحواف، أحجام "
             "الأذين والبطينين، ضغط الشريان الرئوي المقدَّر) والشرايين التاجية (LMCA وLAD "
             "وLCx وRCA). اللي يتكتب في دراسة الإيكو بيظهر جنب خانته في لوح القلب ويدخل "
             "منحناها — مش بيتكتب في الخانة بداله، والطبيب هو اللي يكتب. جهاز اتعمل قبل كده "
             "بيظهر له في «خانات القياس» كارت «أضف الخانات الناقصة»: بيزوّدها في الآخر "
             "ومش بيلمس أي خانة موجودة.",
             "<b>The echo completes the heart panel, it is not a second copy.</b> The echo "
             "device's template has the shunt measurements (defect diameter, shunt direction, "
             "Qp:Qs, gradient, rims, atrial and ventricular sizes, estimated PA pressure) and "
             "the coronary arteries (LMCA, LAD, LCx, RCA). What a study records shows beside "
             "its box in the heart panel and joins its curve — it is not written into the box; "
             "the doctor writes that. A device set up earlier gets an «Add the missing fields» "
             "card in «Measurement fields»: it appends them and touches no existing field."),
        ],
    },
    {
        # Opt-in: a clinic whose families fill their prescriptions outside has
        # no counter, and the prescription writer never depended on this.
        "key": "pharmacy",
        "module": "pharmacy",
        "icon": "prescription2",
        "title": ("الصيدلية", "The pharmacy"),
        "lines": [
            ("<b>الجرعة بالكيلو والتعارضات كانوا موجودين من زمان، ومااتعملوش "
             "تاني.</b> الجرعة في <b>dosing</b> والتعارض والحساسية في "
             "<b>rx_safety</b>، وشاشة الروشتة بتوريهم للطبيب من سنين. نسخة "
             "تانية من أي واحد فيهم كانت هتبقى مجموعة تانية من الأرقام "
             "الإكلينيكية — الحاجة الوحيدة اللي البرنامج ده عمره ما بيعملها "
             "مرتين.",
             "<b>The dose by weight and the interactions already existed and "
             "are not rebuilt.</b> The paediatric dose lives in <b>dosing</b>, "
             "the interaction and allergy checks in <b>rx_safety</b>, and the "
             "prescription writer has shown both to the doctor for years. A "
             "second copy of either would be a second set of clinical numbers "
             "\u2014 the one thing this program never does twice."),
            ("<b>اللي مكانش موجود هو التسليم نفسه.</b> الروشتة كانت بتتكتب "
             "وتتطبع وتخلص خلاص من ناحية البرنامج: العلبة بتخرج من الرف "
             "والمخزن مايعرفش، ومحدش بيتحاسب. الشاشة دي هي الكاونتر — "
             "الطابور، والمراجعة، والتسليم.",
             "<b>What did not exist is the handover.</b> A prescription was "
             "written, printed, and that was the end of it as far as this "
             "software was concerned: the box left the shelf without the "
             "clinic\u2019s own stock knowing, and nothing was charged. This "
             "is the counter \u2014 the queue, the review and the handover."),
            ("<b>الصيدلي بيشوف نفس اللي الطبيب شافه.</b> ده مقصود: عين تانية "
             "بتقرا كتاب تاني مش عين تانية.",
             "<b>The pharmacist sees exactly what the doctor saw.</b> That is "
             "the point: a second pair of eyes reading a different rulebook is "
             "not a second pair of eyes."),
            ("<b>سؤال، مش رفض.</b> الصيدلي اللي بيقرا جرعة شايفها غلط شغلته "
             "إنه يقولها للي كتبها. بيتسجّل كـ<b>سؤال</b> والصنف بيفضل قابل "
             "للتسليم — لأن الرد غالباً «أيوة أنا قاصدها»، والأهل واقفين. "
             "وصيدلية تقدر ترفض روشتة هي صيدلية الروشتات بتتكتب من حواليها.",
             "<b>A question, never a veto.</b> A pharmacist who reads a dose "
             "they think is wrong has one job: to say so, to the person who "
             "wrote it. It is recorded as a <b>question</b> and the line stays "
             "dispensable \u2014 the answer is usually \u201cyes, I meant "
             "it\u201d and the family is standing there. A pharmacy that can "
             "block a prescription is one prescriptions get written around."),
            ("<b>الصنف من غير علبة من رفنا بيتصرف بره، وده الطبيعي.</b> "
             "العيادة اللي بتكتب روشتات والأهل بيصرفوها من الصيدلية اللي "
             "تحت مالهاش دعوة بالشاشة دي خالص: مفيش حاجة بتخرج من مخزننا "
             "ومفيش حاجة بتتحاسب — نفس قاعدة أمر الدوا اللي مش مربوط برف، "
             "والسرير اللي مالوش سعر.",
             "<b>A line with no box of ours on it is filled outside, and that "
             "is the normal case.</b> A clinic that writes prescriptions for "
             "families to fill at the pharmacy downstairs is untouched by this "
             "screen: nothing leaves our stock and nothing is charged \u2014 "
             "the same rule as a ward order with no shelf behind it and a bed "
             "with no rate on it."),
            ("<b>واللي بيتسلّم بيتحاسب وبيخرج من الرف في نفس اللحظة.</b> "
             "السطر بيتحط على فاتورة الديسك، والعلبة بتطلع بإذن صرف واحد "
             "راكب على الفاتورة، فتكلفة البضاعة المباعة بتتقيّد في نفس "
             "القيد. والسطر مالوش خدمة، يعني مفيش نسبة طبيب — محدش بياخد "
             "نسبة على علبة اتسلّمت من على كاونتر.",
             "<b>And what is handed over is charged and leaves the shelf in "
             "the same act.</b> The line goes on the desk\u2019s invoice and "
             "the box leaves under one issue document riding on it, so the "
             "cost of goods is journalled in the same posting. The line "
             "carries no service and therefore no doctor commission \u2014 "
             "nobody\u2019s percentage rides on a box being handed across a "
             "counter."),
            ("<b>والنص التاني من المهنة: مراجعة علاج المنوّمين.</b> الكاونتر "
             "ده الصيدلية اللي بتصرف — طابور ناس واقفة بورق. الصيدلة "
             "الإكلينيكية هي اللي المستشفى بتشتريها: حد بيقرا ورقة علاج كل "
             "طفل في سرير، على وزنه وعلى الأربع حاجات التانية اللي هو "
             "عليها، ويقول للطبيب حاجة **قبل** ما الجرعة تتاخد.",
             "<b>And the other half of the profession: the inpatient chart "
             "review.</b> The counter is the dispensing pharmacy \u2014 a "
             "queue of people holding paper. Clinical pharmacy is what a "
             "hospital buys: somebody who reads the drug chart of every child "
             "in a bed, against that child\u2019s weight and the four other "
             "things they are on, and says something to the doctor "
             "<b>before</b> a dose is given."),
            ("<b>واللوحة بتسأل نفس سؤال الراوند: مين محدش عدّى عليه "
             "النهاردة.</b> ورقة علاج اتراجعت الاتنين ما بتقولش حاجة عن الدوا "
             "اللي اتكتب الأربع. والمراجعة **صف**، مش علامة: إقامة مفيهاش "
             "أسئلة شكلها زي إقامة محدش فتحها، ودول حقيقتين متعاكستين.",
             "<b>And the board asks the round\u2019s own question: whose "
             "chart has nobody been through today.</b> A chart reviewed on "
             "Monday says nothing about the drug started on Wednesday. The "
             "review is a <b>row</b>, not a tick: a stay with no queries on "
             "it looks exactly like a stay nobody opened, and those are "
             "opposite facts."),
            ("<b>والسؤال بيوصل للطبيب في الشاشة اللي هو فيها.</b> السؤال "
             "بيتكتب من الصيدلية وبيظهر على شاشة الإقامة، والطبيب بيرد من "
             "هناك — لأنه أصلاً ما بيفتحش مديول الصيدلية. سؤال مالوش رد إلا "
             "من شاشة اللي المفروض يرد عليها مش بيقدر يفتحها هو سؤال محدش "
             "بيرد عليه، والصيدلي يفضل مستني من غير ما يعرف الفرق بين ده "
             "وبين إن حد تجاهله.",
             "<b>And the question reaches the doctor on the screen they are "
             "already on.</b> It is written from the pharmacy and appears on "
             "the stay screen, and the reply goes back from there \u2014 "
             "because the doctor cannot open the pharmacy module at all. A "
             "question answerable only on a screen the person who has to "
             "answer it cannot reach is a question nobody answers, and the "
             "pharmacist waits with no way to tell that from being ignored."),
            ("<b>وتدخّل الصيدلي بقى بيانات تتعد.</b> من ملف الطفل في الصيدلية "
             "← «تدخّل الصيدلي الإكلينيكي»: نفس خانات الفورمة — نوع المشكلة "
             "(مفيش دواعي، جرعة غلط: الجرعة/المرات/الطريقة/السرعة، تداخل: "
             "دوا/دوا أو أكل أو تحليل، حالة من غير علاج، دوا اتكتب وما "
             "اتداش، اختيار غلط، أعراض جانبية)، والأهمية، والنتيجة المتوقعة، "
             "وتعليق لكل جزء — على أمر دوا أو جرعة أو من غيرهم. الطبيب بيرد "
             "من صفحة الإقامة: قبل، قبل بتعديل، رفض. «تدخلات الصيدلي "
             "الإكلينيكي» بتعد بالنوع والقسم ونسبة القبول، وكل تدخل بيتطبع "
             "على ورقة A4 بلوجو العيادة. والدوا ما بيتوقفش بيه.",
             "<b>And the pharmacist's intervention is now data that can be "
             "counted.</b> From the child's chart in the pharmacy → "
             "“Clinical pharmacist intervention”: the form's own "
             "boxes — the problem (no indication; dosage: dose, frequency, "
             "route, rate; interaction: drug/drug, food or lab; an untreated "
             "condition; prescribed and not given; wrong drug; side effects), "
             "the urgency, the expected outcome and a comment on each — "
             "on an order, a dose, or neither. The doctor answers on the stay "
             "screen: accepted, modified, rejected. “Clinical pharmacist "
             "interventions” counts them by kind and department with the "
             "share accepted, and each prints as an A4 form with the "
             "clinic's logo. It never stops a drug."),
            ("<b>والنص التاني من الصيدلة الإكلينيكية شغل بنش مش قراية: "
             "تحضير أدوية العنابر.</b> قبل راوند الصبح حد بيحضّر جرعات كل "
             "طفل لليوم، مكتوب عليها اسمه. ده في أغلب المستشفيات الجزء "
             "الأكبر من الشغلانة، والبرنامج مكانش عنده ليه حاجة خالص: "
             "الجرعة مكانتش موجودة كصف إلا لحظة ما الممرضة تسجّل إنها "
             "اتعطت، فسؤال «دوا الطفل ده جاهز؟» مكانش ليه إجابة في أي مكان.",
             "<b>And the other half of clinical pharmacy is bench work rather "
             "than reading: making the wards\u2019 doses up.</b> Before the "
             "morning round somebody makes up each child\u2019s doses for the "
             "day, labelled with their name. In most hospitals that is the "
             "larger half of the job, and the program had nothing for it at "
             "all: a dose existed only at the moment a nurse recorded giving "
             "it, so \u201cis this child\u2019s drug ready?\u201d had no "
             "answer anywhere."),
            ("<b>والعدد حساب على أمر الطبيب نفسه.</b> كل ٦ ساعات ليوم = "
             "أربعة، وخلاص — مش حكم على اللي الطفل محتاجه. والأمر «عند "
             "اللزوم» مالوش عدد أصلاً، لأن مفيش ساعة هو مستحق فيها، "
             "والبرنامج ما بيدّعيش إنه عارف تبعتوا كام.",
             "<b>And the count is arithmetic on the doctor\u2019s own "
             "order.</b> Six-hourly for a day is four, and that is all it "
             "ever is \u2014 never a judgement about what a child needs. A "
             "\u201cwhen needed\u201d order has no count at all, because "
             "there is no hour it is owed at, and the program does not pretend "
             "to know how many to send up."),
            ("<b>و«هو جه؟» بيتسأل عند الترولي، فبيتجاوب عند الترولي.</b> "
             "لوحة دورة الدوا بتقول «متحضّر» جنب الأمر — مش على شاشة "
             "الصيدلية اللي كانت هتخلّي حد يمشي في الطرقة عشان يعرف. "
             "والعنبر اللي بياخد دواه من رفه ما بيشوفش الكلام ده أصلاً.",
             "<b>And \u201cis it here?\u201d is asked at the trolley, so it "
             "is answered at the trolley.</b> The drug round board says "
             "\u201cmade up\u201d beside the order \u2014 not on the "
             "pharmacy\u2019s own screen, which would send somebody down a "
             "corridor to find out. A ward that takes its drugs off its own "
             "shelf never sees any of it."),
            ("<b>وأدوية عالية الخطورة — والقايمة بتاعة المستشفى نفسها.</b> "
             "معايير إدارة الدواء بتقول كده بالنص: المستشفى بتبني قايمتها من "
             "استخدامها هي ومن أخطاءها هي اللي حصلت أو كادت. فالبرنامج ما "
             "بيجيش بقايمة جاهزة — قسم أورام أطفال وعيادة في قرية مش خايفين "
             "من نفس الأدوية، والغلط في القايمة دي غلط في الأدوية اللي "
             "بتقتل لما تغلط.",
             "<b>And high-alert medicines \u2014 the list is the "
             "hospital\u2019s own.</b> The medication-management standards "
             "say so in as many words: the hospital builds its list from its "
             "own utilisation and its own errors and near misses. So nothing "
             "ships with the software \u2014 a paediatric oncology unit and a "
             "village clinic do not fear the same molecules, and being wrong "
             "about this list is being wrong about the medicines that kill "
             "people when they go wrong."),
            ("<b>والسبب مطلوب مع الاسم.</b> «أنسولين» في قايمة ومفيش حاجة "
             "جنبه ما بيقولش لممرضة الليل حاجة؛ «أخطاء بعشر أضعاف — لازم حد "
             "تاني يراجع الوحدات» بيقولها كل حاجة. والعلامة بتظهر عند "
             "الترولي مش على شاشة الصيدلية بس: علامة عايشة عند الصيدلية "
             "بتحذّر اللي مش ماسك السرنجة.",
             "<b>And the reason is required with the name.</b> "
             "\u201cInsulin\u201d on a list with nothing beside it tells a "
             "night nurse nothing; \u201cten-fold errors \u2014 a second "
             "person checks the units\u201d tells them everything. And the "
             "flag appears at the trolley, not only on the pharmacy\u2019s "
             "screen: a warning that lives with the pharmacy warns the person "
             "who is not holding the syringe."),
            ("<b>وأدوية بتتلخبط في بعضها.</b> أزواج الأسماء المتشابهة، "
             "والقايمة بتاعة المستشفى برضه: اللي بيتلخبط بيعتمد على اللي على "
             "الرفوف وعلى خط اللي بيكتب وعلى اللغة. والزوج متخزّن مرة واحدة "
             "وبيتقري في الاتجاهين، فمستحيل ينحذف نصه ويحذّر في اتجاه واحد — "
             "ودي طريقة كل قايمة أزواج بتتكتب بالإيد بتقع بيها.",
             "<b>And look-alike, sound-alike pairs.</b> The hospital\u2019s own "
             "list again: which names get mixed up depends on the shelves, the "
             "handwriting and the language. A pair is stored once and read "
             "both ways, so it cannot end up half-deleted and warning in one "
             "direction only \u2014 the failure mode of every hand-maintained "
             "pair list."),
            ("<b>وتبليغ أخطاء الدواء — ومفيش خانة لمين غلط.</b> نظام تبليغ "
             "فيه خانة زي دي ما بيجمّعش حاجة بعد أول شهر، وده أقدم درس في "
             "سلامة المرضى. اللي بيتسجّل: المرحلة، والدوا، واللي حصل، وهل "
             "وصل للطفل ولا اتمسك. والنتيجة بتصنيف NCC MERP من A لـI، لأن "
             "مستشفى بتقارن ربع بربع محتاجة نفس الخانات اللي الناس كلها "
             "بتستعملها.",
             "<b>And medication-error reporting \u2014 with no field for who "
             "made the mistake.</b> A reporting system with one collects "
             "nothing after the first month, the oldest finding in patient "
             "safety. What is recorded is the stage, the drug, what happened "
             "and whether it reached the child. The outcome uses the NCC MERP "
             "index A\u2013I, because a hospital comparing its own quarters "
             "needs the same buckets as everybody else."),
            ("<b>واللي اتمسك قبل ما يوصل هو النص المفيد.</b> غلط اتمسك عند "
             "الكاونتر ماأذاش حد وهو أرخص درس ممكن؛ ونظام بيسجّل بس اللي وصل "
             "للأطفال بيجمّع الدروس الغالية بس. عشان كده البلاغ مش محتاج طفل "
             "أصلاً. <b>والملخّص هو اللي قايمة الخطورة بتتراجع عليه</b> — "
             "وده بالظبط اللي المعيار طالبه: القايمة تتبني من أخطاء المستشفى "
             "نفسها، يعني لازم يكون فيه حاجة بتعدّها.",
             "<b>And the near miss is the valuable half.</b> An error caught "
             "at the counter harmed nobody and is the cheapest possible "
             "lesson; a system that records only what reached a child collects "
             "the expensive lessons only. So a report needs no patient. "
             "<b>And the summary is what the high-alert list is revised "
             "against</b> \u2014 which is exactly what the standard asks: the "
             "list is built from the hospital\u2019s own errors, so something "
             "has to be counting them."),
            ("<b>ومطابقة أدوية الخروج.</b> داخل على إيه، وعليه إيه دلوقتي، "
             "وخارج على إيه — تلات قوايم جنب بعض. والمقارنة على المادة "
             "الفعالة مش على الاسم، لأن العنبر بيكتب «أوجمنتين» والقايمة "
             "بتقول «أموكسيسيلين/كلافولانيك»، ومقارنة بالنص كانت هتعتبرهم "
             "دوا جديد ودوا اتوقف. <b>والشاشة ما بتقررش حاجة</b>: تكمّل ولا "
             "توقّف قرار، وبرنامج بيحلّها لوحده بيكون بيكتب روشتة خروج محدش "
             "أمضاها.",
             "<b>And discharge reconciliation.</b> What they came in on, what "
             "they are on now, what they go home with \u2014 three lists side "
             "by side. Matched on the active ingredient rather than the name, "
             "because a ward writes \u201cAugmentin\u201d against a home list "
             "that says \u201camoxicillin/clavulanate\u201d and a text "
             "comparison would call that a new drug and a stopped one. <b>The "
             "screen decides nothing</b>: continuing and stopping are both "
             "decisions, and a program that resolved them quietly would be "
             "writing a discharge prescription nobody signed."),
            ("<b>ومراجعة الصيدلي للأمر قبل الصرف — بتتسجّل وما بتتفرضش.</b> "
             "المعايير بتطلب إن صيدلي يبص على الأمر قبل ما يتصرف، والبرنامج "
             "بقى يسجّل مين راجع وإمتى ويقول مين مااتراجعش. بس ما بيمنعش: "
             "مستشفى الساعة تلاتة بالليل ومفيش صيدلي موجود بتدي المضاد "
             "الحيوي، وبرنامج بيرفض ده هيتلف من حواليه آخر أول ليلة — وده "
             "إزاي أي إجراء بيبطل يعني حاجة. الفجوة بتتعرض وتفضل معروضة، "
             "نفس اختيار توقيع الخروج من غرفة العمليات.",
             "<b>And the pharmacist\u2019s check before dispensing is "
             "recorded, never enforced.</b> The standards ask that a "
             "pharmacist review an order before it is dispensed, and the "
             "program now records who checked and when, and says which orders "
             "nobody has. It does not block: a hospital at three in the "
             "morning with no pharmacist on site still gives the antibiotic, "
             "and a program that refused would be worked around by the end of "
             "the first night \u2014 which is how a control stops meaning "
             "anything. The gap is made visible and kept visible, the same "
             "choice the surgical sign-out makes."),
            ("<b>واللي البرنامج مش هيعمله، ومهم يتقال:</b> ما بيختارش مذيب "
             "ولا حجم ولا مدة تسريب ولا مدة صلاحية بعد الخلط، وما بيركّبش "
             "تغذية وريدية، وما بيعدّلش جرعة على وظائف كلى. كل واحدة من دي يا "
             "رقم إكلينيكي يا كتاب قواعد — ونفس القاعدة اللي منعت البرنامج "
             "يخترع حد تنبيه بتمنعه يخترع دول. العيادة اللي عندها وصفتها "
             "بتكتبها على الأمر، حيث بني آدم كتبها.",
             "<b>And what the program will not do, which is worth saying "
             "plainly:</b> it does not choose a diluent, a volume, an infusion "
             "time or a stability window, it does not formulate parenteral "
             "nutrition, and it does not adjust a dose for a kidney. Every one "
             "of those is a clinical number or a rulebook, and the same rule "
             "that stopped it inventing an alert threshold stops it inventing "
             "these. A clinic with its own recipe writes it on the order, "
             "where a person wrote it."),
            ("<b>والدوا بيتاخد عادي والسؤال مفتوح.</b> الرد غالباً «أيوة أنا "
             "قاصدها» والطفل في السرير، وصيدلية تقدر توقف دوا العنبر هي "
             "صيدلية العنبر بيكتب من حواليها. والسؤال بيفضل مكتوب بعد الرد: "
             "اللي اتسأل واللي رجع هو السجل، ومسحه كان هيسيب جرعة اتغيّرت "
             "من غير حاجة تقول ليه.",
             "<b>And the drug goes on being given while the question is "
             "open.</b> The answer is usually \u201cyes, I meant it\u201d "
             "and the child is in the bed; a pharmacy that can stop a "
             "ward\u2019s drug is one the ward writes around. The question "
             "stays on the order after it is answered: what was asked and "
             "what came back is the record, and clearing it would leave a "
             "changed dose with nothing saying why."),
            ("<b>وعمرها ما بترفض علبة عشان العدد بتاعنا بيقول الرف فاضي.</b> "
             "الصيدلية سلّمت، وده حصل. البرنامج اللي بيرفض يسجّله عشان عدّه "
             "بيقول حاجة تانية بيكون استبدل حقيقة بترتيب — الحركة بتتسجّل، "
             "والرصيد مسموح له ينزل تحت الصفر، والفرق ده شغل الجرد مش دوا "
             "الطفل.",
             "<b>And a box is never refused for want of stock.</b> The "
             "pharmacy handed it over; that happened. A program that declines "
             "to record it because its own count disagrees has replaced a true "
             "fact with a tidy one \u2014 the movement is posted, the stock is "
             "allowed to go negative, and the difference is the store\u2019s "
             "to reconcile rather than a medicine to take back off a child."),
        ],
    },
    {
        "key": "growth",
        "module": "growth",
        "icon": "graph-up",
        "title": ("مخططات النمو", "Growth charts"),
        "lines": [
            ("منحنيات <b>WHO</b> (٠–٥ سنوات) و<b>CDC</b> (٢–٢٠ سنة) للوزن "
             "والطول ومحيط الرأس وBMI، بقيم LMS الرسمية.",
             "<b>WHO</b> (0–5 y) and <b>CDC</b> (2–20 y) curves for weight, "
             "height, head circumference and BMI, from the official LMS "
             "tables."),
            ("لكل قياس <b>Percentile</b> و<b>Z-score</b>، والقياسات بتتجمع "
             "تلقائياً من الزيارات مع إمكانية الإضافة اليدوية.",
             "Every point carries its <b>percentile</b> and <b>Z-score</b>; "
             "measurements are collected from visits automatically and can be "
             "added by hand."),
            ("<b>تنبيه الانحراف</b> عند ±2 (انتباه) و±3 (تنبيه) لأحدث قياس.",
             "<b>Deviation flag</b> at ±2 (watch) and ±3 (alert) on the latest "
             "measurement."),
        ],
    },
    {
        "key": "vaccinations",
        "module": "vaccinations",
        "icon": "shield-plus",
        "title": ("التطعيمات", "Vaccinations"),
        "lines": [
            ("<b>جدول كل طفل حسب عمره</b> مع تسجيل الجرعة ورقمها، وشهادة تطعيم "
             "قابلة للطباعة.",
             "<b>An age-based schedule per child</b> with dose recording and a "
             "printable vaccination certificate."),
            ("<b>«تبدأ بأنهي تطعيم؟»:</b> في صفحة تطعيمات الطفل، تحت «خطة "
             "التطعيمات المتفق عليها»، التطعيمات الاختيارية لسنّه مترتبة بدرجة: "
             "السن (مناسب دلوقتي 50، فات بس ينفع 35، جاي بعدين 10)، وأخ أو أخت "
             "<b>مربوط في ملف العيلة</b> أخده +30، و«اللي أخدوا A عندنا أخدوا X» لحد +25 "
             "(لو A أخده 150 طفل فأكتر وX في 35% منهم ومرة ونص أكتر من العادي، بيتحسب "
             "مرة كل يوم). عالية من 75 ومتوسطة من 55، وجنب كل واحد السبب. «أضف للخطة» "
             "بضغطتك، و«رسالة للأهل» بتفتح رسالة تقدر تعدّلها قبل الواتساب — وسطر الأخ "
             "ما بيتكتبش غير لو الربط في ملف العيلة. التطعيم الحكومي الإجباري مش فيها.",
             "<b>«Which vaccine first?»:</b> on the child's vaccination page, under "
             "the agreed plan, the optional vaccines for the child's age are ranked: "
             "the age (right now 50, passed but still allowed 35, later 10), a brother "
             "or sister <b>linked in the family file</b> who had it +30, and «those who "
             "had A here had X» up to +25 (when A was given to 150 children or more, X "
             "to 35% of them and 1.5 times the usual; counted once a day). High from 75, "
             "medium from 55, each with its reason. «Add to plan» is your press, and "
             "«Message to parents» opens a message you can change before WhatsApp — the "
             "sibling line is written only when the family file links them. The "
             "national vaccines are not in it."),
            ("<b>شلل الأطفال سلسلة واحدة (OPV + IPV):</b> كارت في صفحة تطعيمات "
             "الطفل بيعدّ الفموي والحقن مع بعض (والـIPV اللي جوه السداسي أو "
             "الخماسي) بقاعدة نشرة منظمة الصحة العالمية (يونيو ٢٠٢٢): ٣ bOPV "
             "و٢ IPV، وجرعة الولادة ما بتتحسبش منهم. بيقول اللي اتحسب واللي "
             "ما اتحسبش وليه، والناقص، وأول يوم ممكن للجرعة الجاية، وإن النشرة "
             "ما فيهاش سن أقصى. رأي جنب الجدول — ما بيغيّرش أي ميعاد فيه.",
             "<b>Polio as one series (OPV + IPV):</b> a card on the child's "
             "vaccination page counts oral and injected doses together (with "
             "the IPV inside a hexavalent or pentavalent) by WHO's position "
             "paper (June 2022): 3 bOPV and 2 IPV, the birth dose not counted "
             "among them. It says what counted and what did not and why, what "
             "is missing, the earliest day for the next dose, and that the "
             "paper sets no upper age. Advice beside the schedule — it "
             "changes no date on it."),
            ("<b>الحصبة والنكاف والحصبة الألمانية والجديري — كل مكوّن لوحده:</b> "
             "كارت في صفحة تطعيمات الطفل بيعدّ كل مكوّن بالجرعات اللي فيها هو بس: "
             "الحصبة المنفردة (M) للحصبة بس، وMR للحصبة والحصبة الألمانية، وMMR "
             "للتلاتة، وMMRV للأربعة. بقواعد CDC للمقارنة: الجرعة بتتحسب من سن ١٢ "
             "شهر (ولحد ٤ أيام قبله)، جرعتين لكل مكوّن، و٢٨ يوم على الأقل بينهم، "
             "والجديري الجاية بعد ٣ شهور تحت ١٣ سنة. بيقول اللي ما اتحسبش وليه، "
             "والناقص، وأول يوم للجاية، واللقاحات اللي في الكتالوج فيها كل الناقص. "
             "الجدول المصري هو المرجع — الكارت ما بيغيّرش أي ميعاد فيه. لقاح عيادة "
             "بكود تاني: علّم مكوناته من الكتالوج ← المعلومات الطبية ← «مكونات اللقاح».",
             "<b>Measles, mumps, rubella and varicella — each component on its "
             "own:</b> a card on the child's vaccination page counts each "
             "component only by the doses that carry it: measles-only (M) for "
             "measles alone, MR for measles and rubella, MMR for the three, MMRV "
             "for all four. By CDC's rules, for comparison: a dose counts from 12 "
             "months (up to 4 days before), two doses per component, at least 28 "
             "days apart, and the next varicella dose 3 months on under 13 years. "
             "It says what did not count and why, what is missing, the earliest "
             "day for the next dose, and the catalogue vaccines that carry "
             "everything missing. The Egyptian schedule is the reference — the "
             "card changes no date on it. A clinic vaccine under another code: "
             "tick its components in the catalogue → medical information → "
             "«Vaccine components»."),
            ("<b>مكونات كل مستحضر:</b> من الكتالوج ← صفحة اللقاح ← «مكونات كل مستحضر». "
             "كل مستحضر ليه مكوناته (Hexaxim: دفتيريا، تيتانوس، سعال ديكي لاخلوي، IPV، "
             "كبدي ب، Hib — والخماسي الحكومي: سعال ديكي خلوي ومفيهوش IPV). البرنامج "
             "بيقراها من التركيبة المكتوبة أو من اسم اللقاح ويكتب «مقروءة»، والطبيب أو "
             "المدير يراجعها ويحفظها فتبقى «العيادة أكّدتها». السعال الديكي بيتسجل "
             "لاخلوي (aP) أو خلوي (wP)، ولو ما اتعرفش بيقول كده. كروت شلل الأطفال "
             "والحصبة وجدول CDC لنقص المناعة بيقروا منها، والمكونات مش بتغيّر أي ميعاد، "
             "ومستحضرين شايلين نفس المكونات مش بيتحسبوا زي بعض. المكونات بتظهر "
             "مختصرة جنب كل مستحضر في الكتالوج، وكل تعديل بيتسجّل في سجل النشاط.",
             "<b>What is in each product:</b> catalogue → the vaccine's page → "
             "«What is in each product». Each product has its own antigens (Hexaxim: "
             "diphtheria, tetanus, acellular pertussis, IPV, hepatitis B, Hib — the "
             "government pentavalent: whole-cell pertussis and no IPV). The program "
             "reads them from the written composition or the vaccine's name and says "
             "«read»; a doctor or the administrator checks and saves them, and they "
             "become «confirmed by the clinic». Pertussis is recorded as acellular "
             "(aP) or whole-cell (wP), and says so when nobody knows. The polio and "
             "measles cards and the CDC immunodeficiency table read this list; it "
             "changes no date, and two products carrying the same antigens are not "
             "counted as the same. The antigens show in short beside each product "
             "in the catalogue, and every change is written to the activity log."),
            ("<b>داء الكلب كورس مش جرعة:</b> مش في الجدول بالسن. من صفحة تطعيمات الطفل ← «كورس "
             "داء الكلب» الدكتور يختار البروتوكول — بعد التعرّض: منظمة الصحة (٤ جرعات: ٠، ٣، ٧، ١٤) "
             "أو المصري (٥ جرعات: ٠، ٣، ٧، ١٤، ٢٨)، أو متطعّم قبل كده (٠، ٣)، أو قبل التعرّض (٠، ٧) — "
             "ويسجّل متطعّم قبل كده ولا لأ وفئة التعرّض. الجرعات بتتحسب من اليوم صفر (يوم أول "
             "جرعة فعلاً)، والتذكير بيروح لكل جرعة، والكارت بيسأل عن الجلوبيولين المناعي (RIG) "
             "لحد ما حد يجاوب. وتقدر توقّف الكورس بسبب. والكورس كمان في تبويب التطعيمات في الكشف: "
             "تفتحه من هناك، والجرعة الجاية قدامك بزرار «إعطاء»، وحجم الجرعة مكتوب جنب كل منتج "
             "(Verorab ‎0.5 مل، Rabipur ‎1 مل).",
             "<b>Rabies is a course, not a dose:</b> not in the schedule by age. From the "
             "child's vaccinations page → «Rabies course» the doctor picks the protocol — "
             "after exposure: WHO (4 doses: 0, 3, 7, 14) or Egyptian (5 doses: 0, 3, 7, "
             "14, 28), previously vaccinated (0, 3), or pre-exposure (0, 7) — and records "
             "whether the child was vaccinated before and the exposure category. Doses are "
             "dated from day 0 (the real first dose), each one is reminded, and the card "
             "asks about rabies immunoglobulin (RIG) until somebody answers. A course can "
             "be stopped with a reason. The course is on the visit's vaccines tab too: open "
             "it there, the next dose is in front of you with «Give», and each product's "
             "dose volume is beside it (Verorab 0.5 mL, Rabipur 1 mL)."),
            ("<b>جرعة سعار من «إضافة سجل»:</b> لو مفيش كورس مفتوح، الفورم بيطلب البروتوكول وبيعرض "
             "تواريخ كل الجرعات وتنبيه الـ RIG، والجرعة دي بتبقى اليوم صفر. من غير بروتوكول مش "
             "بتتسجّل — إلا جرعة اتاخدت برّه زمان (علّم «اتاخد برّه»)، وده تاريخ مش بيطلع عليه تذكير. "
             "الطفل اللي متسجّل له جرعات سعار قبل كده الكارت بيقول إنه غالبًا «متطعّم قبل كده». "
             "الكارت بيقول وصل فين («٢/٤ جرعة») ولما يكمل «الكورس اكتمل ✓»، وجرعة يوم ٣ مش "
             "بتطلّع تحذير «بدري» — التحذير بس لو جرعتين في نفس اليوم. <b>البروتوكولات بتاعة "
             "العيادة:</b> إدارة التطعيمات ← داء الكلب ← «بروتوكولات الكورس»: عدّل الاسم والأيام "
             "وسؤال الـ RIG، أو ضيف بروتوكول، أو اكتب في ملاحظة المصري رقم النشرة اللي ماشيين "
             "عليها (ساعتها تنبيه «اتأكد من المصدر» بيختفي). الكورس المفتوح بيفضل على أيامه. "
             "الجرعة اللي ليها فترة بتتكتب «14-28»: بتظهر «اليوم ١٤–٢٨»، مستحقة من يوم ١٤، "
             "ومتأخرة بس بعد يوم ٢٨ (زي الجرعة الرابعة في بروتوكول منظمة الصحة).",
             "<b>A rabies dose from «Add record»:</b> with no course open, the form asks for "
             "the protocol and shows every dose's date and the RIG alert, and this dose is "
             "day 0. Without a protocol it is not recorded — except a dose given elsewhere "
             "long ago (tick «given elsewhere»), kept as history with nothing reminded. A "
             "child with rabies doses on file is said to be most likely «vaccinated before». "
             "The card says how far the course is («2/4 doses») and «Course complete ✓», "
             "and the day-3 dose no longer warns «too soon» — only two doses on one day do. "
             "<b>The clinic's protocols:</b> Vaccine management → Rabies → «Course "
             "protocols»: edit the name, the days and the RIG question, add a protocol, or "
             "write the circular you follow in the Egyptian one's note (the «confirm the "
             "source» warning then goes). An open course keeps its days. A dose with a "
             "window is written «14-28»: it shows «day 14–28», is due from day 14 and "
             "late only after day 28 (WHO's fourth dose)."),
            ("الجرعة اللي بتتاخد في العيادة <b>بتتخصم من المخزن تلقائياً</b> "
             "(الأقرب انتهاءً أولاً)، والأمبولة متعددة الجرعات محسوبة.",
             "A dose given in the clinic <b>deducts from stock "
             "automatically</b> (first-expiry-first-out), and multi-dose vials "
             "are accounted for."),
            ("<b>متابعة الالتزام</b> على مستوى العيادة + <b>تذكيرات</b> واتساب "
             "للجرعات المستحقة.",
             "<b>Compliance tracking</b> clinic-wide, plus WhatsApp "
             "<b>reminders</b> for due doses."),
            ("<b>إدارة التطعيمات</b>: اللقاحات، الأصناف التجارية، والجداول "
             "الزمنية — كلها من الشاشة.",
             "<b>Manage vaccinations</b>: vaccines, brands and schedules — all "
             "from the screen."),
            ("<b>Bexsero (السحائي B) من نشرة هيئة الدواء:</b> عدد الجرعات والمسافات "
             "والمنشطة بيتحددوا من سن الطفل يوم أول جرعة، والمسافة بشهور التقويم. في ٢–٥ "
             "شهور المسافة بين أول جرعتين بتحدد 3+1 ولا 2+1 (جرعة واحدة بس = 2+1). كل "
             "منشطة ليها آخر حد، وبعده تظهر «فاتت» ومفيش تذكير. الجرعة اللي اتاخدت قبل "
             "ميعادها، أو أول جرعة قبل شهرين، تظهر «محتاج مراجعة طبيب». الأرقام في «إدارة "
             "التطعيمات» ← الجداول: «أقل فاصل (شهور)» و«آخر حد».",
             "<b>Bexsero (MenB) by the Egyptian Drug Authority's leaflet:</b> the "
             "number of doses, the intervals and the booster follow the child's age "
             "on the day of the first dose, and intervals are calendar months. At "
             "2–5 months the gap between the first two doses tells 3+1 from 2+1 "
             "(one dose only = 2+1). Each booster has a last day; after it the dose "
             "reads «expired» and no reminder is sent. A dose given before its "
             "time, or a first dose before two months, reads «needs a doctor's "
             "review». The numbers are under «Manage vaccinations» → schedules: "
             "«Min interval (months)» and «Last day»."),
            ("<b>MenQuadfi (السحائي ACWY):</b> عدد الجرعات بيتحدد من سن الطفل عند أول "
             "جرعة من عائلة ACWY كلها — لو أخد Menactra أو Nimenrix قبلها بتتحسب. من ٦ "
             "أسابيع لأقل من ٦ شهور ٤ جرعات، من ٦ لـ١١ شهر جرعتين، من ١٢ لـ٢٣ شهر جرعتين "
             "بينهم ٩٠ يوم، ومن سنتين جرعة. بعدها جرعة عند ١١ سنة ومنشطة عند ١٦. القواعد "
             "بتيجي <u>متوقفة</u> لحد ما الأطباء يراجعوا الجدول: «إدارة التطعيمات» ← "
             "المكورات السحائية ACWY ← «الجداول» ← «قواعد العمر الخاصة بكل اسم تجاري» ← "
             "«شغّل القواعد» (للطبيب أو المدير)، والمصادر مكتوبة جنبها. منشطات الأطفال "
             "الأكثر عرضة بيحددها الطبيب.",
             "<b>MenQuadfi (meningococcal ACWY):</b> the number of doses follows the "
             "child's age at the first dose of any ACWY vaccine — a Menactra or "
             "Nimenrix dose before it counts. Six weeks to under six months is four "
             "doses, six to eleven months two, twelve to twenty-three months two, 90 "
             "days apart, and from two years one. Then a dose at eleven years and a "
             "booster at sixteen. The rules arrive <u>off</u> until the doctors "
             "review the table: «Manage vaccinations» → Meningococcal ACWY → "
             "«Schedules» → «Age rules for each trade name» → «Turn the rules on» "
             "(a doctor or the manager), with the sources beside them. Boosters for "
             "children at higher risk are the doctor's to set."),
            ("<b>سن المستحضر من نشرته:</b> تحت كل صنف تجاري سطر بيقول آخر سن "
             "تتاخد فيه الجرعة ومصدره. نشرة الصنف (EMA أو FDA) مكتوبة بجملتها "
             "ولينكها، ولو النشرة الأوروبية والأمريكية مختلفين (Menveo وBexsero) "
             "الاتنين مكتوبين والأوروبية هي الافتراضي. الدكتور أو المدير يفتح "
             "«تعديل» على الصنف ← «سن المستحضر» ويختار النشرة المعتمدة عندهم، "
             "أو يكتب سن بنفسه — وساعتها لازم يقول: <u>النشرة نفسها اتغيرت</u> "
             "ولا ده <u>تعديل خاص بالعيادة أو المستشفى</u>، ويكتب السبب. مين "
             "غيّر وإمتى وليه بيظهر تحت الصنف، وتحميل الكتالوج تاني ما بيمسحش "
             "اختيارهم.",
             "<b>A product's age limit, from its label:</b> under each brand a "
             "line says the last age a dose may be given and where that comes "
             "from. The brand's label (EMA or FDA) is quoted with its link; "
             "where the EU and US labels disagree (Menveo, Bexsero) both are "
             "quoted and the EU one is the default. A doctor or the "
             "administrator opens «Edit» on the brand → «Product age limit» "
             "and chooses the label their clinic follows, or writes their own "
             "limit — and then must say whether <u>the label itself "
             "changed</u> or this is <u>the clinic's or hospital's own "
             "decision</u>, with the reason. Who changed it, when and why "
             "shows under the brand, and reloading the catalogue keeps their "
             "choice."),
            ("<b>الجداول المزروعة تتعدّل.</b> البرنامج بيزرع جداول من "
             "المرجع، وبيعلّم عليها «للمراجعة» لأنها <u>متوقّع</u> إنها "
             "تحتاج تظبيط: النشرة بتتغيّر، والعيادة ممكن تمشي على CDC مش "
             "على نشرة الشركة. من شاشة الجداول تقدر تعدّل كل جرعة في مكانها "
             "— السن، الحد الأدنى والأقصى للفاصل، وعلامة البوستر — وتقدر "
             "تفتح «تعديل الجدول ومصدره» عشان تغيّر <b>مصدر المعلومة</b> "
             "نفسه والاسم ونطاق السن والصنف التجاري. خانة فاضية معناها «مفيش "
             "قيمة»، مش «سيبها زي ما هي».",
             "<b>Seeded schedules are meant to be corrected.</b> The program "
             "seeds schedules from the reference and marks them "
             "\u201cfor review\u201d because they are <u>expected</u> to need "
             "it: leaflets are revised, and a clinic may follow the CDC rather "
             "than the manufacturer's label. On the schedules screen each dose "
             "row is edited in place \u2014 age, minimum and maximum interval, "
             "and the booster tick \u2014 and \u201cEdit this schedule and its "
             "source\u201d changes <b>where the information came from</b>, "
             "along with the name, age band and brand. An empty box means "
             "\u201cno value\u201d, not \u201cleave it alone\u201d."),

            ("<b>قبل ما تدّي الجرعة، البرنامج بيتأكد من 4 حاجات وبيقولك</b>: "
             "إن الجرعة دي مش متسجّلة قبل كده، إن الكورس مش خلص، إن الفاصل "
             "الزمني عن الجرعة اللي قبلها كفاية (بيطلع تحذير بالأيام والحد "
             "الأدنى)، وإنه بيخصم من <u>أقرب أمبولة انتهاءً</u>. التحذير "
             "بتاع الفاصل <b>تحذير مش منع</b> — القرار قرارك.",
             "<b>Before a dose is given the program checks four things and "
             "tells you</b>: that this dose is not already recorded, that the "
             "course is not finished, that enough time has passed since the "
             "previous dose (a warning naming the days and the minimum), and "
             "it deducts from the <u>nearest-expiry</u> vial. The interval "
             "warning is a <b>warning, not a block</b> — the call is yours."),

            ("<b>معلومات كل لقاح طبياً</b> — الأمراض اللي بيغطيها، السن "
             "الأدنى والأقصى، موانع الاستعمال، الاحتياطات، الأعراض الجانبية، "
             "أقل فاصل بين الجرعات، ملاحظات التطعيم مع لقاحات تانية، "
             "وملاحظات اللحاق (catch-up)، والمصدر. كلها بتتكتب من شاشة "
             "اللقاح وبتظهر للي بيدّي الجرعة.",
             "<b>Each vaccine's medical information</b> — diseases covered, "
             "minimum and maximum age, contraindications, precautions, adverse "
             "events, minimum interval, co-administration and catch-up notes, "
             "and the source. All entered on the vaccine's screen and shown to "
             "whoever gives the dose."),

            ("<b>جرعة اتاخدت برّه العيادة</b> بتتسجّل بعلامة «خارج العيادة» "
             "ومكانها. ده بيخلّي الجرعة في ملف الطفل — فالكورس ما بيبتديش من "
             "الأول — من غير ما تتخصم من مخزنك ولا تدخل في فلوسك.",
             "<b>A dose given elsewhere</b> is recorded as \u201cgiven "
             "outside\u201d with the place. That keeps it in the child's "
             "record \u2014 so the course is not restarted \u2014 without "
             "touching your stock or your books."),

            ("<b>الجرعة المسجّلة غلط بتتصلّح، مش بتتمسح وتتكتب تاني.</b> من "
             "الملف تقدر تغيّر <b>رقم الجرعة</b> وتاريخها وهل كانت برّه "
             "العيادة. ده موجود عشان تاريخ متنقول من برنامج قديم بيرقّم "
             "الجرعات بترتيب تواريخها هو شايفها — طفل خد اتنين عندك وواحدة "
             "برّه والبوستر عندك بيطلع 1 و2 و3 وهو في الحقيقة 1 و3 و4. "
             "البرنامج بيخمّن، وانت بتصحّح.",
             "<b>A dose recorded wrongly is corrected, not deleted and "
             "re-entered.</b> From the file you can change its <b>dose "
             "number</b>, its date, and whether it was given outside. This "
             "exists because a history imported from an old program numbers "
             "doses by the order of the dates it can see \u2014 a child who "
             "had two here, one elsewhere and the booster here comes out 1, 2, "
             "3 when they are really 1, 3, 4. The program infers; you "
             "correct."),

            ("<b>لقاحين مختلفين لنفس المرض بيكمّلوا بعض.</b> طفل خد 3 جرعات "
             "سينفلوريكس وبعدين بريفينار مش بيبتدي من الأول. من شاشة اللقاح "
             "تقول «الجرعات دي بتُحتسب من الكورس ده» وتحدد لحد أنهي جرعة. "
             "من غير ده الشهادة بتقول إنه واخد الكورس كله من صنف واحد، وده "
             "مش صحيح.",
             "<b>Two different products can continue one course.</b> A child "
             "who had three Synflorix and then a Prevenar does not start "
             "again. On the vaccine's screen you say \u201cdoses of this one "
             "count towards that course\u201d, up to a dose number you set. "
             "Without it the certificate reads as a whole course of one "
             "brand, which is not what happened."),

            ("<b>الشهادة بتقول الاسم التجاري لكل جرعة</b> والاسم العام فوقه، "
             "وبتميّز الجرعة المنشطة. وفيها كود QR بيفتح صفحة تحقق — الجهة "
             "اللي استلمت الشهادة تقدر تتأكد إنها طالعة من عندك.",
             "<b>The certificate names the brand on every dose</b> with the "
             "generic name above it, and marks a booster as a booster. It "
             "carries a QR code opening a verification page, so whoever "
             "receives it can check it came from you."),
        ],
    },
    {
        # Dentistry is opt-in, so `visible_to` hides this from every clinic
        # that has not switched the module on — which is most of them. A
        # paediatric practice is not shown a guide to a tooth chart it does
        # not have.
        "key": "dentistry",
        "module": "dentistry",
        "icon": "emoji-smile",
        "title": ("عيادة الأسنان", "The dental clinic"),
        "lines": [
            # Added after the module shipped with no way into it: the screens
            # existed and nothing linked to them. A guide that describes what
            # a chart does and not how to open it teaches the wrong half.
            ("<b>إزاي توصله.</b> من ملف المريض ← تاب <b>أسنان</b>، أو من شاشة "
             "الكشف نفسها لما تختار قالب الأسنان. والشريط الجانبي ← أسنان "
             "بيوريك اللي عندهم خطط شغالة دلوقتي.",
             "<b>How to open it.</b> From the patient file, the <b>Teeth</b> "
             "tab — or from the consultation screen itself once the dental "
             "panel is chosen. Sidebar → Dentistry lists the children with a "
             "plan in progress."),
            ("<b>dmft / DMFT من الخريطة:</b> في شاشة الكشف جنب زرار الخريطة بيظهر dmft "
             "(الأسنان اللبنية) وDMFT (الدايمة) متحسوبين من الخريطة نفسها — سن بسن: مسوّس، "
             "وبعده مخلوع، وبعده محشي — ومعاهم الرقم يوم بيوم من الأقدم للأحدث. ما بيتكتبوش "
             "بإيد. وفي لوح الأسنان خانة <b>«آخر تطبيق فلورايد»</b> (تاريخ): تنبيه «ميعاد "
             "الفلورايد فات» بيحسب منها بعد عدد الشهور اللي العيادة تكتبه في «تنبيهات التخصصات».",
             "<b>dmft / DMFT from the chart:</b> on the visit screen beside the chart "
             "button, dmft (baby teeth) and DMFT (permanent) are counted from the chart "
             "itself — tooth by tooth: decayed, then extracted, then filled — with the "
             "count day by day, oldest first. They are never typed. The dental panel has "
             "<b>«Last fluoride application»</b> (a date): «fluoride due» counts from it "
             "after the months the clinic writes under «Specialty alerts»."),
            ("<b>الترتيب من الأول للآخر.</b> افتح الخريطة ← دوس على السن ← "
             "سجّل الحالة والسطح ← «ضيف للخطة» (بياخد رقم السن والسطح معاه) ← "
             "كمّل بنود المسوّدة وسعّرها ← اعرضها على الأهل ← «قبول الخطة» "
             "والعربون ← وكل جلسة علّم البند اللي اتعمل.",
             "<b>The order, start to finish.</b> Open the chart → tap the "
             "tooth → record the condition and the surface → \u201cadd to "
             "plan\u201d (it carries the tooth and the surface across) → "
             "finish and price the draft → show it to the family → "
             "\u201caccept\u201d with a deposit → then tick each item done "
             "as the sessions happen."),
            ("<b>الشكل بيقول قبل ما تقرا.</b> كل سن مرسوم بشكله — قاطعة، ناب، "
             "ضاحك، ضرس — واللبني أصغر وأفتح. المخلوع بيتشطب ومش بيتشال، لأن "
             "الفراغ نفسه معلومة. وقايمة الأسطح بتتغيّر مع السن: السن الأمامي "
             "مالوش سطح طاحن فمش هيتعرض لك.",
             "<b>The drawing says it before you read it.</b> Each tooth is "
             "drawn as what it is \u2014 incisor, canine, premolar, molar "
             "\u2014 with the primary set smaller and lighter. An extracted "
             "tooth is struck through rather than removed, because the gap is "
             "itself a finding. The surface list follows the tooth: a front "
             "tooth has no biting table, so it is not offered one."),
            ("<b>خريطة الأسنان بترقيم FDI</b> — الرقم نفسه بيقول لبني ولا "
             "دائم: 16 ضرس دائم و55 اللبني اللي فوقه. الفكّين بيتعرضوا مع "
             "بعض على طول، لإن الطفل من 6 لـ12 سنة بيبقى عنده الاتنين، "
             "وخريطة بتوري واحد بس بتوري نص الفم.",
             "<b>An FDI tooth chart</b> \u2014 the number itself says primary "
             "or permanent: 16 is the adult molar, 55 the baby one above it. "
             "Both dentitions are always on one page, because between six and "
             "twelve a child has both and a chart showing one shows half a "
             "mouth."),

            ("<b>الملاحظة بتتسجّل على سطح، مش على سن.</b> تسوس على سطح "
             "العض في 55 وحشو على السطح اللي بينه وبين 54 دول حاجتين. "
             "الأسنان الأمامية ملهاش سطح عض والضروس ملهاش حرف قاطع — "
             "البرنامج بيرفض سطح مش موجود في السن ده بدل ما يخزّنه.",
             "<b>A finding belongs to a surface, not to a tooth.</b> Caries on "
             "the biting surface of 55 and a filling between 55 and 54 are two "
             "different facts. Front teeth have no biting table and molars no "
             "incisal edge \u2014 a surface the tooth does not have is refused "
             "rather than stored."),

            ("<b>مفيش حاجة بتتمسح.</b> سن اتحشى السنة اللي فاتت وبيتسوّس "
             "تاني السنة دي ليه تاريخ، والتاريخ ده هو الحجة للتلبيسة. "
             "الخريطة بتوري الأحدث لكل سطح، والملف ماسك الباقي.",
             "<b>Nothing is deleted.</b> A tooth filled last year and decayed "
             "again this year has a history, and that history is the argument "
             "for a crown. The chart shows the latest per surface; the file "
             "keeps the rest."),

            ("<b>الخطة هي الفلوس.</b> المسوّدة بتتكتب وتتسعّر وتترمي من غير "
             "أي أثر في الدفاتر. لما الأهل يوافقوا، «قبول الخطة» بيطلع "
             "<u>فاتورة واحدة بإجمالي متفق عليه</u> — مش فاتورة لكل خطوة — "
             "وكل بند فيها مكتوب عليه السن، عشان الأب يقدر يقارن الكشف "
             "بفم ابنه. بعد القبول الخطة ما بتتعدّلش: ده اللي الأهل "
             "وافقوا عليه.",
             "<b>The plan is the money.</b> A draft is written, priced and "
             "thrown away with nothing in the books. When the family agrees, "
             "\u201caccept\u201d raises <u>one invoice for the agreed "
             "total</u> \u2014 not one per step \u2014 and every line names "
             "its tooth so a parent can hold the statement against their "
             "child's mouth. An accepted plan is not editable: it is what the "
             "family agreed to."),

            ("<b>الدفعة المقدمة دفعة عادية على الفاتورة دي</b> — نفس الرصيد "
             "المتبقي، ونفس كشف الحساب، ونفس تقرير الأعمار. تقدر تحدد نسبة "
             "مقدم في الإعدادات (<b>dental_deposit_percent</b>) والشاشة "
             "هتقولها، <b>بس مش هتمنع أقل منها</b>: أهل بيدفعوا النص "
             "النهاردة والباقي الأحد ده يوم عادي، وبرنامج بيرفض فلوسهم "
             "برنامج الناس بتلفّ حواليه. وتنفيذ بند من الخطة <b>ما بيحاسبش "
             "تاني</b> — الخطة اتحاسبت مرة واحدة عند القبول.",
             "<b>A deposit is an ordinary payment on that invoice</b> "
             "\u2014 same running balance, same statement, same aging report. "
             "You can set an asking percentage in settings "
             "(<b>dental_deposit_percent</b>) and the screen will show it, "
             "<b>but it never refuses less</b>: a parent paying half today and "
             "the rest on Sunday is a normal afternoon, and a program that "
             "refuses their money is one the desk works around. Carrying out a "
             "planned item <b>does not bill again</b> \u2014 the plan was "
             "billed once, at acceptance."),

            ("<b>الخريطة بتناول السن للخطة، ومش بتقترح العلاج.</b> السن "
             "اللي عليه حاجة بيتعلّم، وبيتبعت للمسوّدة برقمه والسطح بتاعه "
             "والملاحظة — <u>من غير إجراء ولا سعر</u>. التسوس ممكن يكون حشو "
             "أو بتر عصب أو خلع حسب عمقه وعمر السن، وده حكمك انت قدام "
             "الطفل. برنامج يقرا «تسوس» ويكتب «حشو» بيوصف علاج من كلمة.",
             "<b>The chart hands a tooth to the plan; it does not suggest the "
             "treatment.</b> A tooth with something on it is marked and can be "
             "sent to the draft with its number, its surface and the finding "
             "\u2014 <u>and no procedure and no price</u>. Caries can be a "
             "filling, a pulpotomy or an extraction depending on how deep it "
             "has gone and how long the tooth has left, and that is your call "
             "in front of the child."),

            ("<b>حافظ المسافة.</b> ضرس لبني راح بدري بيسيب مكان بتزحف عليه "
             "الأسنان اللي جنبه، والضاحك اللي تحته بيلاقي المكان قافل. "
             "الخريطة <b>بترفع السؤال</b> على الضروس اللبنية (المكان 4 و5) "
             "اللي اتخلعت أو مفقودة ومفيش حاجة ماسكة مكانها، وبتقولك السن "
             "الدائم الجاي رقم كام عشان تبص على الأشعة الصح. <u>البرنامج "
             "ما بيقولش «ركّب حافظ»</u> — القرار على الأشعة وعمر الطفل، "
             "والقواطع الأمامية أصلاً بتفقد مسافة قليلة. لما تركّب واحد "
             "بتسجّله على السن (<b>حافظ مسافة</b>) والتنبيه بيقفل.",
             "<b>Space maintainers.</b> A primary molar lost early leaves a "
             "gap the neighbouring teeth drift into, and the premolar "
             "underneath arrives to find it closed. The chart <b>raises the "
             "question</b> on primary molars (positions 4 and 5) that are gone "
             "with nothing holding the space, and names the permanent tooth "
             "due there so you know which X-ray to read. <u>It never says "
             "\u201cfit one\u201d</u> \u2014 that is the X-ray and the "
             "child's age, and front teeth lose very little space anyway. "
             "Recording a fitted maintainer on the tooth closes the prompt."),

            ("<b>الأسعار بتاعتك انت.</b> تعليم «أسنان» في تصطيب البرنامج "
             "بيزرع قائمة أسعار أسنان أطفال — حشو وبتر عصب وتلبيسة ستانلس "
             "وحافظ مسافة وخلع، واللبني متسعّر غير الدائم. كل سعر وكل "
             "نسبة عمولة بتتعدّل من شاشة الخدمات.",
             "<b>The prices are yours.</b> Ticking \u201cdentistry\u201d in "
             "the setup wizard seeds a paediatric dental price list "
             "\u2014 fillings, pulpotomy, stainless steel crown, space "
             "maintainer, extraction, with primary and permanent priced apart. "
             "Every price and commission is editable on the services screen."),
            # Interceptive orthodontics: what a paediatric clinic actually
            # does about a bite. Deliberately not a full ortho module — see
            # the panel fields in specialty_panels.json.
            ("<b>التقويم الاعتراضي.</b> قالب الأسنان بيسأل عن الإطباق ومكان "
             "الإطباق العكسي والبروز بالمليمتر وعلاقة الأرحاء — ومعاهم "
             "<b>القرار</b> و<b>ميعاد المراجعة</b>. القرار وميعاد المراجعة "
             "هما اللي بيخلوه اعتراضي: التدخل بيشتغل في سن معيّن، والنافذة "
             "بتقفل والطفل بيكبر. ولاحظ إن العادات (مص الصباع، التنفس من "
             "الفم) في نفس القالب — لأنها غالباً هي السبب.",
             "<b>Interceptive orthodontics.</b> The dental panel asks about "
             "the bite, where a crossbite is, the overjet in millimetres and "
             "the molar relation \u2014 and with them a <b>decision</b> and a "
             "<b>review date</b>. Those two are what make it interceptive: "
             "the intervention works at a particular age, and the window "
             "closes while the child grows. Note that the habits \u2014 "
             "thumb, dummy, mouth breathing \u2014 are on the same panel, "
             "because they are often the cause."),
        ],
    },
    {
        # The rota, and deliberately not a corner of `beds`: the night shift
        # is a clinic thing before it is a hospital thing.
        "key": "duty",
        "module": "duty",
        "icon": "calendar-week",
        "title": ("المناوبات ومستحقاتها", "The duty rota and what it owes"),
        "lines": [
            ("<b>ده اتجاه تاني للفلوس، مش شاشة جديدة على القديم.</b> كل رقم "
             "في البرنامج قبل كده كان نصيب من حاجة الأهل دفعوها — سطر في "
             "فاتورة، أو فِي على جرعة. الطبيب المقيم اللي قاعد في القسم من "
             "عشرة بالليل لتمانية الصبح <b>مش بيفوتر على حد</b>، فمفيش فاتورة "
             "نصيبه يتحسب منها. المناوبة مستحق على العيادة نفسها.",
             "<b>This is a second direction for money, not another screen "
             "over the first.</b> Every figure in this program used to be a "
             "share of something a family paid — a line on a bill, a fee "
             "on a dose. A resident sitting in the department from ten at "
             "night until eight in the morning <b>bills nobody</b>, so there "
             "is no invoice to take a share of. Cover is owed by the clinic."),
            ("<b>ومش للمستشفيات بس.</b> العيادة اللي عندها مقيم بيغطّي الليل "
             "بتستعمل نفس الشاشة، والقسم <b>اختياري</b> — عشان كده المناوبات "
             "مديول لوحده مش جزء من الأسرّة. لو كانت جوّه الأسرّة، أكتر "
             "العيادات اللي محتاجاها ماكانتش هتشوفها.",
             "<b>And it is not only for hospitals.</b> A clinic with a "
             "resident covering the night uses the same screen, and the "
             "department is <b>optional</b> — which is why the rota is "
             "its own module rather than part of the beds. Behind the beds, "
             "most of the clinics that need it would never have seen it."),
            ("<b>«مجدولة» مش «اتعملت».</b> الاسم في خانة على جدول الحيطة "
             "خطة، والدفع على خطة دفع على لا حاجة. فالمناوبة بتتكتب وهي "
             "بصفر، ومحدش بياخد عليها حاجة غير لما حد يقول إنها حصلت. "
             "والبرنامج <b>ما بيأكّدش لوحده</b>: مفيش حاجة فيه بتشوف الطرقة "
             "الساعة تلاتة بالليل.",
             "<b>Rostered is not worked.</b> A name in a square on a wall "
             "chart is a plan, and paying for a plan is paying for nothing. "
             "So a duty is written worth zero and pays only once somebody "
             "says it happened. The program <b>never confirms by itself</b>: "
             "nothing in it can see the corridor at three in the morning."),
            ("<b>واللي عدّى يومه ومحدش قال حصل فيه إيه بيفضل باين.</b> مش "
             "بيتقفل ولا بيتحسب — بيتعرض في أول الشاشة. لأن الصفوف دي لو "
             "اتسابت بتتقفل بالتخمين آخر الشهر، وساعتها ليلة اتغطّت بتضيع "
             "وليلة ماحصلتش بتتدفع.",
             "<b>And a duty whose day has passed with nobody speaking for it "
             "stays visible.</b> Not closed and not counted — listed at "
             "the top of the screen. Left alone, those rows get closed by "
             "guesswork at month end, and that is when a night that was "
             "covered is missed and one that was not is paid."),
            ("<b>الشيفتات وأسعارها بتتكتب من الشاشة.</b> الساعات بتختلف من "
             "قسم لقسم ومن بلد لبلد، ورمضان بيحرّكها، والعيادة اللي بتشغّل "
             "شيفتين مش تلاتة مالهاش لازمة مسا فاضي. وفيه سعر خاص للطبيب "
             "لو الاتفاق معاه غير سعر الشيفت — نفس فكرة نسبة الطبيب على "
             "الخدمة. <b>والسعر بيتصوّر على المناوبة ساعة ما تتكتب</b>، "
             "فتعديل السعر في مارس ما بيعيدش كتابة فبراير.",
             "<b>The shifts and their rates are typed on the screen.</b> The "
             "hours differ between departments and countries, Ramadan moves "
             "them, and a clinic that runs two shifts has no use for an empty "
             "evening. A doctor may have their own figure where the agreement "
             "differs — the same shape as a service commission. <b>And "
             "the rate is snapshotted onto the duty when it is written</b>, "
             "so a rate edited in March does not rewrite February."),
            ("<b>والاستشاري حكاية تانية.</b> اللي بيتحاسب بالحالة أو بالزيارة "
             "بيمشي على الفاتورة زي أي خدمة، ونصيبه بيتقرا من <b>سطره هو</b> "
             "مش من الفاتورة كلها. اللي بيتحاسب مبلغ ثابت على المرور كله "
             "بيتكتب هنا كمناوبة. <b>واحدة بس مش الاتنين لنفس اليوم</b> — "
             "غير كده بيتحسب مرتين.",
             "<b>A consultant is a different case.</b> One paid per case or "
             "per visit goes on the bill like any other service, and their "
             "share is read from <b>their own line</b> rather than from the "
             "whole invoice. One paid a flat figure for the round is written "
             "here as a duty. <b>One of the two for a given day, never "
             "both</b> — otherwise it is counted twice."),
            ("<b>ليستة لكل دور</b>: الجراحة · التخدير · التمريض. ليستة واحدة "
             "فيها تلات أنواع ناس محدش يقدر يقراها بسرعة، والسرعة هي السبب "
             "الوحيد لوجودها. والقايمة مفتوحة — مستشفى عايزة ليستة «أشعة» "
             "تحت الطلب تكتبها وتشتغل.",
             "<b>A list per rota</b>: surgery · anaesthesia · nursing. One "
             "list with three kinds of person on it is a list nobody can read "
             "at speed, and speed is the only reason it exists. The list is "
             "open — a hospital that wants a radiology rota types one and it "
             "works."),
            ("<b>«موجود» و«تحت الطلب» حاجتين مختلفتين</b>: واحد تجيبه، وواحد "
             "تكلّمه وتستنّاه. والأجر مختلف — والمهم إن <b>تحت الطلب ما "
             "بياخدش أجر الحضور لو محدش حدّده</b>: العيادة اللي ما اتفقتش على "
             "أجر الليلة اللي في البيت بتشوف خانة فاضية وتتسأل، مش رقم "
             "البرنامج قرّره لوحده.",
             "<b>Present and on call are two different things</b>: one you "
             "fetch, one you ring and then wait for. They pay differently — "
             "and crucially <b>on call never inherits the presence rate</b>: "
             "a clinic that has not agreed what a night at home is worth sees "
             "an empty figure and is asked, rather than having one decided "
             "for it."),
            ("<b>شاشة «مين موجود دلوقتي»</b> (من شاشة العمليات أو "
             "<code>/duty/now</code>): بتقرا الوقت بساعة العيادة وبتطلّع "
             "اللي شغّالين <b>دلوقتي</b> — ودي بتحسب الوردية اللي بتعدّي "
             "نص الليل صح: الساعة اتنين بالليل اللي مغطّي هو نوبتجية "
             "<b>إمبارح</b>. والليستة اللي مفيش عليها حد <b>بتتقال بالاسم</b> "
             "مش بتتساب فاضية.",
             "<b>The \"who is on now\" screen</b> (from the theatre screen or "
             "<code>/duty/now</code>) reads the clinic's clock and shows who "
             "is covering <b>right now</b> — getting the overnight shift "
             "right: at two in the morning the person covering is on "
             "<b>yesterday's</b> rota. And a rota with nobody on it is "
             "<b>named</b> rather than left as an empty column."),
        ],
    },
    {
        "key": "prescriptions",
        "module": "prescriptions",
        "icon": "capsule",
        "title": ("الروشتة والمرجع الدوائي", "Prescriptions & drug reference"),
        "lines": [
            ("<b>اللاكتوز والجلوتين في الدوا (٢ ديسمبر):</b> في «دليل الأدوية» افتح تعديل الدوا، وتحت «اللاكتوز والجلوتين» "
             "اختار لكل واحد: مش معروف / ما اتراجعش (الافتراضي)، خالي منه حسب بيانات الشركة، فيه — مادة غير فعالة، أو فيه — "
             "المادة الفعالة؛ واكتب المصدر (النشرة وتاريخها). من غير مصدر الخانة بتفضل «مش معروف». الفاضي عمره ما بيتقري «خالي». "
             "وتنبيه لوح الهضمي «وُصف دواء يحتوي جلوتين/لاكتوز» بيرن لو آخر روشتة فيها منتج فيه جلوتين لطفل مكتوب عنده سيلياك، "
             "أو لاكتوز لطفل مكتوب عنده عدم تحمّل اللاكتوز. <b>حساسية بروتين اللبن لوحدها (٩ ديسمبر):</b> فيه خانة تالتة "
             "«بروتين لبن البقر» بنفس الاختيارات، والتنبيه بيرن لطفل عنده حساسية بروتين اللبن بس لو المنتج متعلّم إن فيه بروتين لبن — "
             "مش لمجرد إن فيه لاكتوز. ونقص اللاكتاز الخلقي (E73.0) بيطلع سطر لوحده متعلّم «تحذير شديد». وجنب اللاكتوز بتختار "
             "مصدره (بقري / مش بقري / مش معروف) وهل الشركة أكّدت التركيبة، وبيظهروا جنب سطر التنبيه. "
             "<b>السطر الأصفر (١٠ ديسمبر):</b> لطفل عنده حساسية بروتين اللبن، أي دوا متعلّم إن فيه لاكتوز وخانة بروتين "
             "اللبن فيه لسه «مش معروف» بيطلّع سطر أصفر «فيه لاكتوز، وبروتين اللبن ما اتراجعش» — مش تحذير الحساسية ومش بيوقف "
             "الروشتة. ومن «دليل الأدوية» ← «أدوية محتاجة مراجعة بروتين اللبن» قايمة قصيرة بالأدوية اللي اتكتبت فعلاً "
             "لأطفال عندهم الحساسية دي ومحدش راجعها؛ الصيدلي أو المدير يراجعها مرة ويعلّم الخانة.",
             "<b>Lactose and gluten in a medicine (2 Dec):</b> in the drug guide open a product's edit box and, under "
             "«Lactose and gluten», choose for each: not known / not reviewed (the default), free per the maker's data, "
             "contains — inactive ingredient, or contains — active substance; and write the source (the leaflet and its "
             "date). Without a source the box stays «not known», and empty is never read as «free». The digestive "
             "panel's alert «a medicine with gluten/lactose prescribed» fires when the latest prescription has a "
             "product with gluten for a child with coeliac disease on file, or lactose for a child with lactose "
             "intolerance on file. <b>Cow's milk protein allergy on its own (9 Dec):</b> a third box, «cow's milk "
             "protein», takes the same answers, and a child with cow's milk protein allergy is warned only about a "
             "product marked as containing milk protein — never merely for lactose. Congenital lactase deficiency "
             "(E73.0) is its own line, marked as a severe warning. Beside lactose you choose its source (bovine / "
             "non-bovine / not known) and whether the maker confirmed the composition; both show on the alert's line. "
             "<b>The yellow line (10 Dec):</b> for a child with cow's milk protein allergy, a product marked as "
             "containing lactose whose milk protein box is still «not known» shows a yellow line «contains lactose; "
             "milk protein not reviewed» — not the allergy warning, and it does not stop the prescription. From the "
             "drug guide, «Medicines needing a milk protein review» lists only the products actually prescribed to "
             "such children that nobody has reviewed; the pharmacist or the manager reads them once and marks the box."),
            ("<b>دوا مش في الدليل (٢٢ ديسمبر):</b> وانت بتكتب الروشتة (أو الدوا في الزيارة)، لو البحث مالقاش الاسم "
             "بيظهر تحته «مش لاقيه في الدليل — ضيفه للدليل». اضغطه: فوق بيطلع «يمكن قصدك» بأسماء قريبة في الكتابة من "
             "الدليل (اللي فيه سجل الأدوية المصري)، وغالباً الدوا بيكون منهم. لو مش منهم اكتب الاسم والمادة الفعّالة والشكل "
             "والتركيز والشركة والتصنيف، أو اضغط «🔎 هات بياناته»: بيجيبها من السجل الأول، ولو مش فيه بيدوّر على النت "
             "(لو المساعد Claude أو Gemini)، وجنب كل خانة الصفحة اللي اتجابت منها، والخانة اللي ملهاش صفحة بتفضل فاضية. "
             "راجعها واضغط «ضيفه واكتبه»: الدوا بيدخل الدليل «محتاج مراجعة» وبيتكتب في السطر. الجرعة مابتتجابش من النت "
             "أبداً. ولو المادة الفعّالة مكتوبة زي المرجع بالظبط بيتربط بيه، فالحاسبة والتنبيهات بتشتغل. "
             "الصيدلي أو المدير بيراجعه من «دليل الأدوية» ← «اتضافت من الروشتة» (أو من صفحة الصيدلية) ويضغط «اتراجع»، "
             "والمدير بيختار من نفس الصفحة مين يضيف: الدكاترة والمدير (الافتراضي)، أو المدير بس، أو محدش.",
             "<b>A drug not in the guide (22 Dec):</b> while writing a prescription (or a medicine in the visit), when the "
             "search finds nothing, «Not in the guide — Add it to the guide» shows under the field. Press it: «Did you mean» "
             "offers names close in spelling from the guide (which holds the Egyptian register), and the drug is usually one "
             "of them. Otherwise write the name, the active ingredient, the form, the strength, the maker and the class, or "
             "press «🔎 Fetch its details»: the register first, then the web (when the assistant is Claude or Gemini), each "
             "field with the page it came from; a field with no page stays empty. Check them and press «Add and write it»: "
             "the drug joins the guide as «needs review» and goes on the line. A dose never comes from the web. Where the "
             "active ingredient is written exactly as in the reference it is linked, so the calculator and the checks work. "
             "The pharmacist or the manager reviews it from the «Drug guide» ← «Added from prescriptions» (or from the "
             "pharmacy page) and presses «Reviewed»; on the same page the manager chooses who may add: doctors and the "
             "manager (the default), the manager only, or nobody."),
            ("<b>أدوية من غير حساب جرعة:</b> من «دليل الأدوية» ← «أدوية من غير حساب جرعة»: من "
             "روشتات العيادة نفسها، الأدوية اللي اتكتبت ومفيش ورا مادتها الفعّالة جرعة بالكيلو، "
             "الأكتر كتابة الأول، ونسبة التغطية فوق. جنب كل مادة «اكتب القاعدة»: الدكتور يكتب "
             "الجرعة مجم/كجم ومرات اليوم والحد الأقصى، <b>والمرجع إجباري</b> — من غير مرجع ما "
             "بتتحفظش — والروشتة بتحسب بيها على طول. البرنامج ما بيحطش أرقام من عنده.",
             "<b>Drugs with no dose rule:</b> from the «Drug reference» ← «Drugs with no dose "
             "rule»: from the clinic's own prescriptions, the drugs written whose ingredient "
             "carries no dose per kilo, most written first, with the coverage above. Beside "
             "each ingredient «Write the rule»: the doctor writes the dose in mg/kg, times a "
             "day and the maximum, <b>and the reference is required</b> — none, nothing saved "
             "— and the prescription calculates with it at once. The program adds no numbers "
             "of its own."),
            ("<b>روشتة جديدة</b> من داخل الزيارة أو من ملف المريض — بتفتح "
             "مملوءة بالمريض والطبيب والوزن والتشخيص.",
             "<b>New prescription</b> from inside the visit or from the "
             "patient file — it opens pre-filled with patient, doctor, weight "
             "and diagnosis."),
            ("<b>كتالوج الأدوية المصري</b> كامل بالأسماء التجارية، ببحث فوري "
             "عربي/إنجليزي.",
             "<b>The full Egyptian drug register</b> by trade name, with "
             "instant Arabic/English search."),
            ("<b>المرجع الدوائي</b>: الأدوية مرتّبة بالتصنيف الدوائي، وكل مادة "
             "بجرعتها لكل كجم و<b>مصدر</b> الجرعة، والتحذيرات والمتابعة "
             "المطلوبة.",
             "<b>The drug reference</b>: drugs grouped by class, each "
             "ingredient with its per-kg dose and the <b>source</b> of that "
             "dose, its warnings and the monitoring it needs."),
            ("<b>حاسبة الجرعة بالوزن</b>: بتحسب الجرعة والحجم بالملليلتر حسب "
             "التركيز، وبتنبّه لو الجرعة عدّت السقف اليومي.",
             "<b>Weight-based dose calculator</b>: the dose and the millilitres "
             "for the concentration in hand, with a warning when the daily "
             "ceiling is exceeded."),
            ("<b>قوالب روشتات</b> جاهزة لكل طبيب (وتعليمات وعبارات) — كلها "
             "بتتظبط من مكان واحد.",
             "<b>Prescription templates</b> per doctor (plus instructions and "
             "phrases) — all set up in one place."),
            ("<b>شكل الروشتة المطبوعة</b> (الروشتات ← قوالب الطباعة): الترويسة "
             "والهوامش والأجزاء الظاهرة، و<b>التعليمات العامة الثابتة</b> اللي "
             "بتتطبع في آخر كل روشتة بالعربي والإنجليزي، و<b>ترتيب الأجزاء</b> "
             "بأسهم لفوق ولتحت — الترويسة فوق والتوقيع والختم تحت ثابتين. "
             "و«طباعة تجريبية» بتوريك الورقة قبل ما تعتمد.",
             "<b>The printed prescription</b> (Prescriptions → Print templates): "
             "letterhead, margins and the parts shown, the <b>standing "
             "instructions</b> printed at the end of every prescription in "
             "Arabic and English, and the <b>order of the parts</b> with up and "
             "down arrows — the letterhead stays at the top and the signature "
             "and stamp at the foot. A test print shows the paper before you "
             "commit."),
            ("<b>فحص التداخلات والحساسية</b> بيشتغل قبل الحفظ، مش بعده.",
             "<b>Interaction and allergy checks</b> run before saving, not "
             "after."),
        ],
    },
    {
        "key": "inventory",
        "module": "inventory",
        "icon": "box-seam",
        "title": ("المخزون والمشتريات", "Inventory & purchasing"),
        "lines": [
            ("<b>الأصناف والدفعات</b> بتواريخ صلاحية وكميات، مع تنبيهات قرب "
             "الانتهاء والمخزون المنخفض والنفاد.",
             "<b>Items and batches</b> with expiry dates and quantities, plus "
             "near-expiry, low-stock and out-of-stock alerts."),
            ("<b>مستندات مرقّمة</b>: إذن إضافة، صرف، تحويل بين المخازن، مرتجع، "
             "وجرد.",
             "<b>Numbered documents</b>: goods receipt, issue, inter-warehouse "
             "transfer, return and stocktake."),
            ("<b>دورة الشراء</b>: أمر شراء ← اعتماد ← استلام، مع الموردين "
             "وكشوف حساباتهم.",
             "<b>Purchase cycle</b>: order → approval → receipt, with "
             "suppliers and their statements."),
            ("<b>كارت الصنف</b>: الرصيد والقيمة والدفعات والحركة، و<b>مسح "
             "الباركود</b> للإدخال السريع.",
             "<b>Item card</b>: balance, value, batches and movement — plus "
             "<b>barcode scanning</b> for fast entry."),
        ],
    },
    {
        "key": "cashier",
        "module": "finance",
        "capability": "cashier",
        # The till is the one screen reached by module *or* capability — see
        # ``cashier_access``. Reception collects money without being handed the
        # P&L, so gating this section on both would have told a receptionist
        # "you may take payments" in the permissions card and then shown them
        # no section explaining how.
        "access": "any",
        "icon": "cash-coin",
        "title": ("الكاشير والتحصيل", "Cashier & collection"),
        "lines": [
            ("<b>التحصيل في مكان واحد</b>: اختر المريض أو الفاتورة، سجّل الدفع "
             "(نقدي/كارت/مقسّم على أكتر من طريقة) واطبع الإيصال.",
             "<b>Collection in one place</b>: pick the patient or invoice, "
             "record the payment (cash / card / split across methods) and "
             "print the receipt."),
            ("التحصيل <b>بيتطلب وردية مفتوحة</b>، وفيه زر «اقفل ورديتك» عند "
             "التسليم — بيطلع تقرير الوردية (افتتاحي/تحصيل/متوقع/فعلي/فرق).",
             "Collecting <b>requires an open shift</b>, and \"close your "
             "shift\" at handover prints the shift report (opening, "
             "collected, expected, actual, difference)."),
            ("<b>الدفع = وصل</b>: التحصيل في الاستقبال لميعاد النهارده اللي لسه "
             "«محجوز» بيعلّمه «وصل» ويدخّل الطفل طابور الانتظار — خطوة واحدة "
             "بدل اتنين. ميعاد يوم تاني، أو طفل جوّه أصلاً، ما بيتلمسش، والدفع "
             "أونلاين من البيت ما بيعلّمش وصول. والعيادة تقدر تقفلها من "
             "الإعدادات.",
             "<b>Paid means here</b>: collecting at the desk for today's "
             "booking that is still \"scheduled\" marks it arrived and puts "
             "the child in the waiting queue — one step instead of two. A "
             "booking for another day, or a child already inside, is left "
             "alone, and paying online from home does not mark an arrival. "
             "The clinic can turn it off in Settings."),
            ("<b>شاشة التحصيل بعمودين</b>: الخدمات والخصم على جنب، و«التحصيل» "
             "على الجنب التاني ثابت وزرار التأكيد دايماً باين. «تحصيل كامل» "
             "مكتوب عليه المبلغ، و«العميل ادّى» بيقترح المبلغ بالظبط وأقرب "
             "فلوس فوقه والباقي يظهر كبير. المبلغ ما بيتكتبش لوحده — الكاشير "
             "هو اللي يدوس.",
             "<b>The collect screen in two columns</b>: the services and the "
             "discount on one side, «Collect» on the other, kept on screen with "
             "the confirm button always in view. «Collect in full» shows its "
             "amount, and «Handed over» offers the exact total and the notes "
             "just above it, with the change shown large. The amount is never "
             "filled in by itself — the cashier presses."),
            ("<b>حساب العيلة في شاشة التحصيل</b>: لو العيلة (الطفل أو إخواته) "
             "عليها فواتير قديمة مفتوحة بتظهر فوق بمبلغها وزرار «حصّلها» يفتح "
             "كل فاتورة. ولو ليها رصيد يظهر «اخصم من رصيد العيلة» — الرصيد "
             "ما بيتخصمش غير لو علّمت عليه.",
             "<b>The family's account on the collect screen</b>: open bills "
             "of the child or their brothers and sisters show at the top with "
             "their amounts, and «Collect» opens each one. Credit on the "
             "account shows as «Use the family's credit» — it is used only "
             "when ticked."),
            ("<b>طريقة الدفع ورقم العملية</b>: شاشة التحصيل بتفتح على آخر طريقة "
             "العيلة دفعت بيها (كاش، فيزا، إنستاباي…) ومكتوب تحتها «آخر مرة دفعوا "
             "…» — المبلغ بيفضل فاضي لحد ما تكتبه. ولو الطريقة فيزا أو إنستاباي "
             "أو تحويل أو محفظة تظهر خانة «رقم العملية» (اختياري): اكتب الرقم "
             "اللي على إشعار التحويل أو ورقة الماكينة، وهيظهر في الإيصال وفي "
             "الفاتورة وكشف الوردية عشان تلاقي التحويل في كشف البنك.",
             "<b>Payment method and reference number</b>: the collect screen "
             "opens on the method the family paid by last time (cash, card, "
             "InstaPay…) with «Paid by … last time» under it — the amount "
             "stays empty until you type it. For card, InstaPay, transfer or "
             "wallet a «Reference no.» box appears (optional): type the number "
             "on the transfer notice or the machine slip, and it shows on the "
             "receipt, the invoice and the shift report so the transfer can be "
             "found in the bank statement."),
            ("<b>الاسترداد بالبند</b>: في الفاتورة وفي شاشة التحصيل، افتح «استرداد» "
             "وعلّم البنود اللي هترجع والمبلغ بيتحسب لوحده (أو اكتبه، أو «المبلغ "
             "كله»). اختار السبب: الخدمة اتلغت، اتحسبت غلط، اتدفعت مرتين، اتحولت "
             "لخدمة تانية (وده الأحسن يتعمل من «تغيير الخدمة»)، أو سبب تاني وتكتبه. "
             "طريقة الرد بتبدأ بالطريقة اللي العيلة دفعت بيها. وقبل ما تضغط بيقولك: "
             "أقصى مبلغ يرجع، وهيروح للمدير ولا هيرجع على طول، وللمدير والحسابات بس: "
             "نصيب الدكتور هيقل كام (بنصيب البنود اللي اترجّعت، أو بالنسبة لو العيادة "
             "اختارت كده من الإعدادات). والاسترداد النقدي ما يعدّيش اللي في الدرج.",
             "<b>Refund by line</b>: on the invoice and on the collect screen, "
             "open «Refund» and tick the lines going back — the amount works "
             "itself out (or type it, or «All of it»). Pick the reason: service "
             "cancelled, charged wrongly, paid twice, changed to another service "
             "(better done through «Service change»), or another reason you "
             "write. The method starts on how the family paid. Before you press, "
             "it says the most that can go back, whether it goes to a manager or "
             "back now, and — to the manager and finance only — how much the "
             "doctor's share drops (the returned lines' own share, or in "
             "proportion if the clinic chose that in the settings). A cash "
             "refund cannot take more than the drawer holds."),
            ("<b>إيصال الاسترداد</b>: أول ما الفلوس ترجع (على طول أو بعد موافقة "
             "المدير) بيظهر كارت فيه ٣ زراير: إيصال حراري، إيصال عادي A5 فيه مكان "
             "لتوقيع ولي الأمر إنه استلم المبلغ وتوقيع الموظف، وواتساب للأهل برسالة "
             "فيها المبلغ والفاتورة والطريقة. والإيصال موجود بعد كده من سطر الاسترداد "
             "في جدول المدفوعات في الفاتورة («إيصال الاسترداد»).",
             "<b>Refund receipt</b>: as soon as money goes back (straight away or "
             "after a manager approves) a card shows three buttons: a thermal "
             "receipt, a plain A5 receipt with lines for the parent to sign that "
             "they took the money and for the staff member, and WhatsApp to the "
             "parents with the amount, invoice and method. The receipt stays "
             "reachable from the refund row in the invoice's payments table "
             "(«Refund receipt»)."),
            ("<b>موافقة المدير على الخصم</b> (مقفولة لحد ما تفتحها من الإعدادات): "
             "خصم يدوي من حد مش مدير، أكبر من النسبة اللي الاستقبال يقدر يعملها لوحده، "
             "ما بيتحطش على السطر على طول. السطر بيفضل بسعره الكامل ومكتوب عليه "
             "«خصم مستني موافقة المدير»، والمدير بيطلعله تنبيه تحت فيه «موافق» و«لا»، "
             "وفي الجرس «خصومات مستنية موافقتك»، وكمان في شاشة «خصومات مستنية موافقة» "
             "في الحسابات وعلى الفاتورة نفسها. اللي طلب الخصم بيعرف الرد في الجرس. "
             "<b>مين يوافق</b> بتختاره من الإعدادات («مين اللي يوافق على الخصم»)، "
             "زي دكتور العيادة، والطلب بيروحله هو في الجرس والتنبيه. لو ما اخترتش حد "
             "بيروح للمديرين، والمدير يقدر يرد من القائمة في أي وقت. ولو علّمت على "
             "«الخصومات المسمّاة كمان تستنى الموافقة»، خصم الإخوة أو النادي اللي البرنامج "
             "بيحطه لوحده، أو اللي الاستقبال بيختاره من القائمة، بيستنى بنفس النسبة. "
             "تغطية التأمين وخصم العيلة عمرهم ما بيستنوا.",
             "<b>Manager's discount approval</b> (off until switched on in "
             "Settings): a manual discount by a non-manager, past the share the "
             "desk may give alone, does not go on the line at once. The line "
             "keeps its full price marked «discount waiting for a manager», and "
             "the manager gets a notice at the bottom with «Approve» and «No», "
             "«Discounts waiting for you» in the bell, and the «Discounts "
             "waiting for approval» screen in Finance and on the bill itself. "
             "Whoever asked hears the answer in their bell. <b>Who approves</b> "
             "is chosen in Settings («Who approves a discount») — the clinic's "
             "doctor, say — and the request goes to them in the bell and the "
             "notice; none chosen, it goes to the admins, and an admin can always "
             "answer from the list. With «Named discounts wait for approval too» "
             "ticked, a siblings or club discount the program puts on by itself, "
             "or one the desk picks from the list, waits by the same per cent. "
             "Insurance cover and the family discount never wait."),
            ("<b>موافقة المدير على الاسترداد</b>: في «طلبات الاسترداد» تحت كل طلب ٤ "
             "خانات ثابتة: اتدفعت بإيه (ويرجع بإيه لو مختلف)، البنود اللي هترجع، "
             "العيلة استردت كام مرة وكام فلوس الشهر ده (الإخوات بيتحسبوا)، ونصيب الدكتور "
             "هيقل كام (للمدير والحسابات بس). وبعد «موافقة» اللي طلب الاسترداد بيجيله "
             "تنبيه في الجرس «سلّم الفلوس للأهل»، وفي شاشة الكاشير كارت «اتوافق — سلّم "
             "الفلوس» فيه الإيصال وزرار «سلّمت الفلوس». التنبيه ما يروحش غير لما حد "
             "يضغط الزرار.",
             "<b>Manager's refund approval</b>: under each request on «Refund "
             "requests» there are four fixed boxes: how the family paid (and "
             "how it goes back, if different), the lines going back, how many "
             "refunds the family had this month and how much (brothers and "
             "sisters count), and how much the doctor's share drops (manager "
             "and finance only). After «Approve», whoever asked gets a bell "
             "alert «hand the money to the family», and the cashier screen shows "
             "«Approved — hand the money over» with the receipt and a «Handed "
             "over» button. The alert stays until somebody presses it."),
            ("<b>اتدفعت مرتين النهارده؟</b>: لو نفس الطفل دفع نفس الخدمة بنفس السعر في "
             "فاتورتين في نفس اليوم، البرنامج بيقول كده في شاشة الكاشير وفي الفاتورة التانية. "
             "«افتح الاسترداد» بيفتح الاسترداد على الفاتورة التانية والبند متعلّم والسبب "
             "«اتدفعت مرتين» متختار — وانت اللي بتأكد وتضغط (وقواعد موافقة المدير زي ما هي). "
             "ولو كانت مقصودة (جلستين بخار مثلاً) اضغط «مش مكرر» والاقتراح يسكت على الفاتورة دي. "
             "البرنامج عمره ما يرجّع فلوس لوحده.",
             "<b>Paid twice today?</b>: when the same child paid for the same "
             "service at the same price on two bills the same day, the cashier "
             "screen and the second bill say so. «Open the refund» opens the "
             "refund on the second bill with the line ticked and «paid twice» "
             "chosen — you check it and press the button (the manager-approval "
             "rules still apply). If it was on purpose (two nebuliser sessions, "
             "say), press «Not a duplicate» and the suggestion goes quiet for "
             "that bill. The program never refunds anything on its own."),
            ("<b>قواعد الشكل</b>: الرقم والعملة دايماً على سطر واحد في البرنامج كله، "
             "وكروت الأرقام بتتوزع بالتساوي (الستة في شاشة الكاشير صف واحد أو صفين "
             "تلاتة أو تلات صفوف اتنين، عمرها ما تبقى خمسة وواحد لوحده)، والأرقام في "
             "الجداول على جنب واحد رقم تحت رقم، وزراير الصف الواحد بنفس العرض. وفي فتح "
             "الوردية الخانات كلها على خط واحد حتى لو تحت واحدة منهم ملاحظة.",
             "<b>Layout rules</b>: a figure and its currency always stay on "
             "one line across the program; figure cards spread evenly (the "
             "cashier's six are one row, two rows of three or three rows of "
             "two — never five and one); numbers in tables sit on one side, "
             "digit under digit; and the buttons in a row share one width. "
             "When opening a shift the fields stand on one line even when one "
             "has a note under it."),
            ("<b>الإيصال الحراري</b>: لوجو العيادة فوق ولوجو البرنامج تحت مرة واحدة. "
             "من الإعدادات ← اللوجو ← الإيصال الحراري تقدر ترفع «لوجو أبيض وأسود "
             "للطابعة الحرارية»؛ لو مارفعتوش، اللوجو العادي بيتطبع أبيض وأسود بتباين "
             "عالي علشان مايطلعش رمادي مبقّع. ولو «إظهار الشعار في المطبوعات» مقفولة "
             "الإيصال مايطبعش لوجو. الإيصال فيه الساعة ورقم الملف، والأرقام بالعملة "
             "على الحافة، وكل دفعة بطريقتها واللي استلمها، والإجمالي في شريط أسود، "
             "وختم «مدفوع بالكامل» أو «عليه …».",
             "<b>The thermal receipt</b>: the clinic's logo on top and the "
             "program's logo once at the bottom. In Settings → Logo → Thermal "
             "receipt you can upload a «black-and-white logo for the thermal "
             "printer»; without one the usual logo is printed black and white at "
             "high contrast so it does not come out as grey dots. With «show the "
             "logo on printouts» off, the receipt prints no logo. It carries the "
             "time and the file number, figures in currency at the edge, each "
             "payment with its method and who took it, the total in a black bar, "
             "and a «paid in full» or «owes …» stamp."),
            ("<b>باركود الإيصال</b>: تحت كل إيصال حراري رقم الفاتورة باركود. امسحه "
             "بأي سكانر USB في خانة البحث في قايمة الفواتير، والفاتورة تتفتح على طول. "
             "لو كتبت جزء من الرقم أو اسم أو تليفون، بتطلع القايمة زي الأول.",
             "<b>The receipt barcode</b>: every thermal receipt carries the "
             "invoice number as a barcode underneath. Scan it with any USB "
             "scanner into the search box on the invoice list and the invoice "
             "opens at once. Part of a number, a name or a phone still gives the "
             "list, as before."),
            ("<b>حركة الطباعة</b>: لما الإيصال الحراري يتفتح، بيطلع من تحت الطابعة "
             "سطر سطر على الشاشة، وبعدها شباك الطباعة بيتفتح لوحده. الورقة نفسها "
             "بتتطبع كاملة مرة واحدة. ولو الجهاز متظبط على «حركة أقل» (من إعدادات "
             "ويندوز أو الموبايل)، الإيصال بيظهر على طول من غير حركة.",
             "<b>The printing animation</b>: when the thermal receipt opens it "
             "comes out from under a printer line by line on screen, then the "
             "print dialog opens by itself. The paper prints whole, at once. On "
             "a device set to «reduce motion» (Windows or phone settings) the "
             "receipt shows at once, without it."),
            ("<b>شاشة «تم الدفع» 🖨️</b>: لو اتفعّلت من الإعدادات ← الإيصال الحراري، "
             "بعد التحصيل بتظهر شاشة فوقها طابعة. دوس «اطبع الإيصال»: الإيصال بيطلع من "
             "فتحة الطابعة على الشاشة، ومعاه بيتطبع الإيصال الحقيقي على الطابعة الحرارية. "
             "بعدها «اطبعه تاني» لنسخة كمان، أو «اقطع الإيصال» وهو بيقع، و«رجوع للمواعيد». "
             "ومن صفحة الفاتورة زرار «شاشة الدفع». من غير التفعيل الإيصال بيتطبع لوحده "
             "ويرجع للمواعيد زي الأول.",
             "<b>The «Payment successful» screen 🖨️</b>: switched on in Settings → the "
             "thermal receipt, checkout opens a screen with a printer on top. Press "
             "«Print receipt»: the receipt feeds out of the printer's slot on screen "
             "and the real slip prints on the thermal printer at the same time. Then "
             "«Re-print receipt» for another copy, or «Tear receipt» and watch it "
             "fall, and «Back to appointments». The invoice page has a «Payment "
             "screen» button too. Switched off, the receipt prints by itself and goes "
             "back to the appointments, as before."),
            ("<b>إيصال الاسترداد وإيصال تغيير الخدمة</b>: بقوا زي إيصال الدفع بالظبط — "
             "نفس قاعدة اللوجو (الأبيض والأسود أو العادي متحوّل)، وباركود رقم الفاتورة "
             "الأصلية تحت، ولوجو البرنامج مرة واحدة، وحركة الطباعة لما يتطبعوا. "
             "إيصال الاسترداد A5 بيفضل باللوجو الملوّن لأنه على طابعة عادية.",
             "<b>The refund receipt and the service-change voucher</b>: now the "
             "same as the payment receipt — the same logo rule (the black-and-"
             "white one, or the usual one turned black and white), the original "
             "invoice number as a barcode underneath, the program's logo once, "
             "and the printing animation when they print. The A5 refund receipt "
             "keeps the colour logo, since it goes to an ordinary printer."),
            ("<b>نفس القواعد في قايمة الفواتير والفاتورة وشاشة التحصيل</b>: فلاتر "
             "قايمة الفواتير خانات بنفس الارتفاع وزرايرها بنفس العرض، والمجاميع تحتها "
             "بالعملة؛ في الفاتورة السعر والكمية والخصم والصافي رقم تحت رقم، والمرتجع "
             "مكتوب بعلامة سالب؛ وفي التحصيل «تحصيل كامل» بيقول المبلغ بالعملة، "
             "والإجمالي في سطر لوحده فوق زرار الإلغاء وزرار التأكيد اللي عمره ما "
             "يتكسر على سطرين.",
             "<b>The same rules on the invoice list, an invoice and the collect "
             "screen</b>: the list's filters are one height and its buttons one "
             "width, with the sums under them in currency; on an invoice the "
             "price, quantity, discount and net stand digit under digit and a "
             "refund shows a minus sign; on the collect screen «Collect in full» "
             "says its amount in currency, and the total sits on its own line "
             "above the cancel and confirm buttons, which never break onto two "
             "lines."),
            ("<b>الدفع الزائد ممنوع</b> — النظام مش بيقبل رصيد سالب على "
             "الفاتورة.",
             "<b>Overpayment is refused</b> — the system will not leave an "
             "invoice with a negative balance."),
            ("<b>تغيير الخدمة</b> (كشف طلع استشارة، أو أي خدمة تانية): من "
             "الفاتورة ⇄ جنب السطر، أو «غيّر الخدمة» على صف الموعد — لصاحب "
             "صلاحية «تغيير الخدمة على الفاتورة» بس. معالج بتلات خطوات: تختار "
             "الخدمة اللي حصلت، يحسب الفرق بنفس تسعير الخزنة (سعر الدكتور، "
             "التأمين، الخصم)، وتكتب السبب وتأكّد. بيرجّع الفرق أو يحصّله "
             "(والاسترداد بيستنى موافقة المدير زي أي استرداد)، ويطبع إيصال "
             "برقمه هو ورقم الإيصال الأصلي، والتغيير بيتطبع كمان على الفاتورة "
             "الكبيرة. الشهر المقفول ما بيتعدّلش.",
             "<b>Changing a service</b> (a consultation that turned out to "
             "be a follow-up, or any other service): from the bill (⇄ beside "
             "the line) or «Change service» on the appointment row — only for "
             "whoever holds «Change a service on a bill». A three-step "
             "wizard: choose what really happened, see the difference priced "
             "the way the till prices (doctor's price, cover, discount), write "
             "the reason and confirm. It gives back or collects the "
             "difference (a refund waits for a manager like any refund) and "
             "prints a voucher with its own number and the original receipt's "
             "number; the A4 bill lists the change too. A closed month is not "
             "changed."),
        ],
    },
    {
        "key": "invoices",
        "module": "finance",
        "icon": "receipt",
        "title": ("الفواتير", "Invoices"),
        "lines": [
            ("<b>فاتورة واحدة للزيارة</b>: الكشف والإجراء والتطعيم اللي "
             "اتعملوا في نفس الزيارة بيتجمعوا على فاتورة واحدة بتستكمل.",
             "<b>One invoice per visit</b>: the consultation, the procedure "
             "and the vaccination done in the same visit go onto one invoice "
             "that keeps filling."),
            ("الحالة تلقائية — <b>مدفوعة / جزئية / غير مدفوعة</b> — مع دفعات "
             "جزئية وتعديل وطباعة وتصدير.",
             "Status is automatic — <b>paid / partial / unpaid</b> — with "
             "part-payments, editing, printing and export."),
            ("الخصم المسمّى (تأمين/نادي/نقابة) <b>بيتطبّق تلقائياً</b> حسب جدول "
             "تغطية الجهة، والكارت المنتهي بينبّهك.",
             "A named discount (insurer / club / syndicate) is <b>applied "
             "automatically</b> from the payer's benefits table, and an "
             "expired card is flagged."),
            ("<b>الدفع أونلاين</b> (لو العيادة مفعّلة بوابة دفع): على الفاتورة "
             "«اعمل لينك دفع بالمتبقي» و«ابعته للأهل واتساب». الفاتورة "
             "<b>ما بتتعلّمش مدفوعة غير لما البوابة نفسها تأكّد</b> — مش "
             "صورة تحويل ولا الصفحة اللي الأهل بيرجعوا عليها — والفلوس "
             "بتنزل في خزنة «تحت التحصيل» بتاعة البوابة لحد ما تتسوّى في "
             "البنك. مبلغ مختلف عن المطلوب ما بيتكتبش على الفاتورة: بيتعلّم "
             "وبيتعرض على حد يراجعه. ومن غير بوابة مفعّلة، التحصيل في "
             "الاستقبال زي ما هو.",
             "<b>Online payment</b> (when the clinic has a gateway switched "
             "on): on the invoice, \"Make a payment link for the balance\" "
             "and \"Send it to the family on WhatsApp\". The bill is "
             "<b>marked paid only when the gateway itself confirms</b> — not "
             "a transfer screenshot, not the page the family lands on — and "
             "the money goes to the gateway's \"under collection\" till "
             "until it settles into the bank. An amount different from the "
             "one asked is not written on the bill: it is flagged for a "
             "person to review. With no gateway on, reception collects "
             "exactly as before."),
        ],
    },
    {
        "key": "services",
        "module": "finance",
        "capability": "finance_manage",
        "icon": "cash-stack",
        "title": ("الخدمات والعمولات", "Services & commissions"),
        "lines": [
            ("<b>الخدمات</b>: السعر والتكلفة وأقصى خصم والكود — والربحية "
             "بتتحسب لك (سعر − تكلفة − عمولة).",
             "<b>Services</b>: price, cost, maximum discount and code — with "
             "profitability computed for you (price − cost − commission)."),
            ("<b>عمولة الطبيب</b> نسبة أو مبلغ، وتقدر تخصّص نسبة مختلفة لكل "
             "طبيب على نفس الخدمة.",
             "<b>Doctor commission</b> as a percentage or a fixed amount, "
             "overridable per doctor on the same service."),
            ("<b>مستهلكات الخدمة</b>: تربط الخدمة بأصناف المخزن، فتتخصم "
             "تلقائياً كل ما الخدمة تتفوتر.",
             "<b>Service consumables</b>: link a service to stock items and "
             "they are deducted automatically whenever it is billed."),
            ("<b>باقات الجلسات</b>: عدد جلسات بسعر واحد. بتتعرّف من نفس "
             "الشاشة (الخدمة · عدد الجلسات · السعر · مدة الصلاحية لو فيه)، "
             "والخدمة بتفضل تتباع بالجلسة زي ما هي — الاتنين مع بعض.",
             "<b>Session packages</b>: a number of sessions for one price, "
             "defined on the same screen (service · sessions · price · an "
             "optional window). The service goes on selling per session "
             "exactly as before — both, side by side."),
            ("<b>الفلوس بتتحرّك مرة واحدة</b>: الباقة بند عادي على فاتورة "
             "عادية. بعد كده كل جلسة بتنزل على فاتورة يومها <b>بصفر</b> "
             "ومكتوب عليها «جلسة ٣ من ١٠» — فالأهل يشوفوا الجلسة اتسجلت "
             "وما اتحاسبوش عليها تاني. والرصيد بيبان في ملف الطفل وعلى شاشة "
             "التحصيل قبل ما حد يقول سعر.",
             "<b>The money moves once</b>: the package is an ordinary line on "
             "an ordinary invoice. Each session then appears on that day's "
             "bill at <b>zero</b>, reading \"session 3 of 10\" — so the "
             "family sees it recorded and is not charged again. The balance "
             "shows on the child's file and on the collect screen before "
             "anybody quotes a price."),
            ("<b>الباقة اللي قربت تخلص مدتها بتتصرف الأول</b>، وباقة اتباعت "
             "ما بتتمسحش — بتتعطّل، عشان اللي الأهل دفعوه يفضل مقروء.",
             "<b>The course closest to expiring is spent first</b>, and an "
             "offer somebody bought is switched off rather than deleted, so "
             "what a family paid for stays readable."),
            ("<b>نوع الحالة</b> (خاصة / مستشفى / طوارئ): نفس العملية بنفس "
             "الجراح بتبقى سعر مختلف وأتعاب مختلفة. تحت «لكل طبيب» في "
             "الخدمة تقدر تحط استثناء لكل نوع: سيب السعر فاضي = سعره "
             "العادي، وسيب العمولة «زي العادي» = عمولته العادية، و«بدون» "
             "معناها ما بياخدش على النوع ده. وحالة من غير نوع بتتسعّر "
             "بسعر الطبيب العادي زي ما كانت بالظبط.",
             "<b>The kind of case</b> (private / hospital / emergency): the "
             "same operation by the same surgeon is a different price and a "
             "different fee. Under \"per doctor\" on the service you can set "
             "an exception per kind — a blank price means their ordinary "
             "price, \"as usual\" means their ordinary commission, and "
             "\"none\" means they are paid nothing on that kind. A case with "
             "no kind prices at the doctor's ordinary rate exactly as before."),
            ("<b>تعليم مكان الجراحة بيتسجّل بناحيته</b> — وبند «تعليم مكان "
             "الجراحة» في الـchecklist بيتقرا منه. خانة بتقول «اتعلّم» من "
             "غير ما تقول <b>أنهي</b> مكان هي بالظبط إزاي عملية بتتعمل في "
             "الناحية الغلط وعليها توقيع بيقول إنها اتراجعت. و<b>«مش منطبق» "
             "إجابة صحيحة</b> — عملية زي اللوز مالهاش ناحية، ومنعها كان "
             "هيخلّي الناس تختار «شمال» عشان تعدّي من الشاشة.",
             "<b>The surgical site is recorded with its side</b> — and the "
             "checklist's site item is read from it. A box saying \"marked\" "
             "without saying <b>which</b> site is precisely how a wrong-side "
             "operation ends up with a signature saying it was verified. And "
             "<b>\"not applicable\" is a correct answer</b> — a tonsillectomy "
             "has no side, and refusing it would have people picking \"left\" "
             "to get past the screen."),
            ("<b>الدم حقيقتين مش واحدة</b>: «محتاج دم؟» قرار الجرّاح، "
             "و«محجوز ومتوفّر؟» جواب بنك الدم. علامة واحدة كانت هتخلّي "
             "«محدش سأل» و«مش محتاج» نفس الجملة — وفي السؤال ده الفرق طفل "
             "بينزف وحد بيتكلّم في التليفون.",
             "<b>Blood is two facts, not one</b>: whether it is needed is the "
             "surgeon's decision, whether it is reserved is the bank's "
             "answer. One flag would make \"nobody asked\" and \"none "
             "needed\" the same sentence — and on this question the "
             "difference is a child bleeding while somebody telephones."),
            ("<b>تقييمين مش واحد</b>: «ما قبل التخدير» قبل بأيام، و<b>«ما "
             "قبل الاستحثاث»</b> في غرفة التخدير قبل الاستحثاث على طول. وبند "
             "<b>«فحص التخدير»</b> في الـchecklist بقى بيتقرا من التاني — "
             "وتقييم من يوم تاني بيتقرا «مش بتاع يوم العملية» مش بيتحسب، لأن "
             "المعيار طالب تقييم <b>فوري</b> مش تقييم موجود في الملف.",
             "<b>Two assessments, not one</b>: the pre-anaesthetic look days "
             "ahead, and the <b>pre-induction</b> one in the anaesthetic room "
             "immediately before. The checklist's <b>anaesthetic item</b> is "
             "read from the second — and one from another day reads as "
             "\"not from the day of the operation\" and does not count, "
             "because the standard asks for an <b>immediate</b> assessment, "
             "not one on file."),
            ("<b>خطة التخدير بستة عناصر</b>: نوع التخدير · تقنية الاستحثاث "
             "بالأدوية وجرعاتها ووقتها · تأمين مجرى الهوا · إدارة السوائل · "
             "اللي اتدّى أثناء التخدير · أي حدث غير معتاد. <b>العناوين من "
             "المعيار والكلام كله من طبيب التخدير</b> — البرنامج ما بيكتبش "
             "ولا كلمة منهم. والأربعة اللي بيتكتبوا قبل الحالة لو ناقص منهم "
             "حاجة <b>بتتسمّى بالاسم</b> مش بتتعدّ.",
             "<b>The anaesthesia plan has six elements</b>: the kind of "
             "anaesthetic · the induction technique with drugs, doses and "
             "times · securing the airway · fluid management · what was given "
             "during · any unusual event. <b>The headings are the standard's "
             "and every word under them is the anaesthetist's</b> — the "
             "program writes none of it. Whatever is missing from the four "
             "written before the case is <b>named</b>, not counted."),
            ("<b>بند «الموافقة» في الـchecklist بيتقرا من الإقرار</b>، مش "
             "بيتعلّم بالإيد. في صفحة العملية بتربط الإقرار اللي بيغطّيها من "
             "إقرارات ملف الطفل، والبند بيتعلّم لوحده لو الإقرار <b>موقّع "
             "ومش مسحوب ومدته سارية يوم العملية</b> — وبيتشال لوحده لو لأ، "
             "حتى لو حد علّمه. الشاشة بتقول السبب بالظبط: مش مربوط · من غير "
             "توقيع · اتسحب · انتهت مدته.",
             "<b>The checklist's consent item is read from the consent</b>, "
             "not ticked by hand. On the case screen you link which of the "
             "child's consents covers it, and the item ticks itself when that "
             "consent is <b>signed, not withdrawn, and still standing on the "
             "day of the operation</b> — and unticks itself when it is not, "
             "however firmly somebody ticked. The screen names which of the "
             "four it is: not linked · unsigned · withdrawn · expired."),
            ("<b>وما بيمنعش العملية</b>: المستشفى ممكن تمشي، والبرنامج "
             "بيسجّل مش بيقفل. اللي مش هيحصل إن النقص ده يتحسب علامة خضرا — "
             "بيفضل ظاهر كنقص في الـchecklist.",
             "<b>And it refuses nothing</b>: a hospital may proceed, and the "
             "program records rather than blocks. What it will not do is show "
             "the gap as a green tick — it stays visible as a missed item."),
            ("<b>الإفاقة والخروج</b>: بعد ما العملية تخلص، زرار «دخلت "
             "الإفاقة»، وبعدين شاشة الخروج. شاشة <b>الإفاقة</b> بتوريك مين "
             "في الأوضة دلوقتي، و<b>مين خلّص ولسه ما خرجش</b> — حتى لو محدش "
             "علّم دخوله الإفاقة أصلاً، وده بالظبط اللي بيتنسي.",
             "<b>Recovery and discharge</b>: when the case finishes, one "
             "press moves the child to recovery, then the discharge screen. "
             "The <b>recovery</b> screen shows who is in the room now and "
             "<b>who finished and has not gone home</b> — including cases "
             "nobody marked into recovery at all, which are exactly the ones "
             "that get forgotten."),
            ("<b>قرار المتابعة ما ينفعش يتسكّت عنه</b>: الخروج بيترفض من غير "
             "إجابة «محتاج متابعة؟ أيوه/لأ». السبب إن «مش محتاج» و«محدش سأل» "
             "لو اتحطوا في خانة واحدة بيبقوا نفس الحاجة — والطفل اللي محدش "
             "شافه تاني بيكون التاني مش الأول.",
             "<b>The follow-up decision cannot be skipped</b>: a discharge is "
             "refused without a yes or no. If \"not needed\" and \"nobody "
             "asked\" share one column they become the same thing — and the "
             "child nobody sees again is the second, not the first."),
            ("<b>تعليمات بعد الجراحة بتتكتب على العملية</b> (في الخدمة)، "
             "وبتتبعت للأهل وهم واقفين على الباب — مش بكرة. العملية اللي "
             "مفيش لها تعليمات ما بتبعتش رسالة فاضية، والشاشة بتقولك إنها "
             "ناقصة عشان تتكتب المرة الجاية.",
             "<b>Post-operative instructions are written per procedure</b> "
             "(on the service) and sent to the family at the door, not "
             "tomorrow. A procedure with none sends nothing rather than an "
             "empty message, and the screen says so, so it can be written "
             "before the next one."),
            ("<b>التخدير بند لوحده</b> لما العيادة تسعّره: الجراح والمخدّر "
             "اتنين بيشتغلوا، وكل واحد أتعابه على بنده. سعّر خدمة "
             "<b>SVC-ANAES</b> بصفر وما هتشوفش البند خالص — العيادة اللي سعر "
             "العملية عندها شامل التخدير ما بيتغيّرش عندها حاجة.",
             "<b>Anaesthesia is its own line</b> where the clinic prices it: "
             "the surgeon and the anaesthetist both worked, and each is paid "
             "on their own line. Leave the <b>SVC-ANAES</b> service at zero "
             "and the line never appears — a clinic whose operation price "
             "already includes the anaesthetic sees no change at all."),
            ("<b>الرعاية التمريضية والطبية — بالطريقتين</b>. المستشفيات "
             "بتحسبها بشكلين: <b>مبلغ يومي</b> بيتضرب في عدد الليالي، أو "
             "<b>نسبة</b> من الفاتورة. البرنامج ما بيختارش لك — انت بتعرّف "
             "القاعدة بشكلها، وتقدر تحط الاتنين مع بعض. والعيادة اللي ما "
             "تعرّفش ولا واحدة ما بيتغيّرش عندها حاجة خالص.",
             "<b>Nursing and medical care — both ways</b>. Hospitals work it "
             "out in two shapes: a <b>daily amount</b> times the nights, or a "
             "<b>percentage</b> of the bill. The program does not choose for "
             "you — you define the rule in its shape, and you may have both. "
             "A clinic that defines neither sees no change at all."),
            ("<b>النسبة بتتحسب على الأقسام اللي انت تسمّيها</b> — الشائع في "
             "مصر إنها على كل حاجة ما عدا الأدوية والدمغة، وده بالظبط اللي "
             "بند الفاتورة اتعمل عشانه. ما تختارش أقسام = الفاتورة كلها. "
             "و<b>النسبة عمرها ما بتتحسب على بند رعاية تاني</b> — لا على "
             "نفسها ولا على التانية.",
             "<b>The percentage is taken of the sections you name</b> — the "
             "common Egyptian practice is everything except medicines and "
             "stamps, which is exactly what the bill-section axis exists for. "
             "Naming none means the whole bill. And <b>a percentage is never "
             "levied on another care charge</b> — not on itself, not on the "
             "other one."),
            ("<b>بند الرعاية بيتصحّح مش بيتزاد</b>: الإقامة الطويلة بتترحّل "
             "كل يوم، ولو البند كان بيتزاد كان رعاية الليلة الرابعة هتتحسب "
             "أربع مرات. وقاعدة بتتقفل بيتشال بندها بدل ما يفضل واقف برقم "
             "إمبارح.",
             "<b>The care line is corrected, not added to</b>: a long stay is "
             "posted every day, and a line that accumulated would bill the "
             "fourth night's nursing four times. A rule switched off has its "
             "line removed rather than left standing at yesterday's figure."),
            ("<b>بند الفاتورة</b> هو اللي الفاتورة بتتجمّع بيه في الملخّص "
             "(إقامة · عمليات · أدوية · مستلزمات …). سيبه فاضي والبرنامج "
             "يستنتجه من تصنيف الخدمة، والقايمة نفسها تتزوّد وتتعدّل من "
             "الشاشة — مفيش كود بيقرا اسم قسم، فالمستشفى تضيف «مستلزمات غرفة "
             "عمليات» وتشتغل نفس الدقيقة.",
             "The <b>bill section</b> is what the summary groups by "
             "(accommodation · surgery · medicines · supplies …). Leave it "
             "blank and the program derives it from the service's category; "
             "the list itself is added to and edited on this screen — no "
             "code reads a section by name, so a hospital adding «theatre "
             "supplies» gets a working section the same minute."),
        ],
    },
    {
        "key": "payers",
        "module": "finance",
        "capability": "finance_manage",
        "icon": "file-earmark-medical",
        "title": ("الجهات والمطالبات", "Payers & claims"),
        "lines": [
            ("<b>استمارة كل شركة:</b> (جهات الدفع ← استمارات الشركات) ارفع صورة الاستمارة "
             "الفاضية مرة، ودوس على البيانات (اسم الطفل، رقم العضوية، الفئة، التشخيص وكوده، "
             "نوع الخدمة، رقم الموافقة، الطبيب، التاريخ…) واسحبها لمكانها. بتطلع مليانة من "
             "الكشف (زرار باسم الاستمارة فوق) ومن كل طلب موافقة — على ورق أبيض بالاستمارة "
             "وراها، أو على ورق الشركة المطبوع بالبيانات بس — والطبيب يوقّع. وزرار «PDF» "
             "يطلّعها ملف PDF جاهز تحفظه أو تبعته، وهو نفس الملف اللي بيتبعت للشركة.",
             "<b>Each payer's form:</b> (Payers → Payer forms) upload the blank "
             "form's picture once, press the facts (child's name, membership "
             "number, plan, diagnosis and code, kind of service, approval number, "
             "doctor, date…) and drag them into place. It prints filled from the "
             "visit (a button with the form's name at the top) and from every "
             "approval request — on plain paper with the form behind, or on the "
             "payer's printed form with the facts alone — and the doctor signs. "
             "«PDF» makes it a PDF file to save or send — the same file that goes "
             "to the payer."),
            ("<b>استمارات المطالبة (زي استرداد AXA):</b> في «استمارات الشركات» بقى فيه "
             "خانات للأقسام الطبية: الأعراض (الشكوى من الكشف)، الفحوصات المطلوبة، الأدوية "
             "(سطر لكل دوا، أو أربع أعمدة: الاسم والجرعة وعدد المرات والمدة — اسحب كل عمود "
             "تحت عنوانه)، الإجراءات، الخطة والمتابعة، إجمالي الفاتورة، تليفون ولي الأمر، "
             "عنوان العيادة وتليفونها، وتاريخ الدخول والخروج لو الطلب على إقامة. ورقم "
             "البوليصة/المجموعة وجهة العمل بيتكتبوا على كارنيه التأمين في ملف الطفل ← "
             "«بيانات المطالبة» من غير تجديد الكارنيه. تاريخ بداية الأعراض البرنامج ما "
             "بيحفظوش، فالدكتور بيكتبه بإيده.",
             "<b>Claim forms (like AXA's reimbursement form):</b> «Payer forms» now has "
             "facts for the medical sections: symptoms (the visit's complaint), investigations "
             "requested, drugs (one per line, or four columns — name, dose, frequency, "
             "duration — each dragged under its heading), procedures, plan and follow-up, the "
             "invoice total, the guardian's phone, the clinic's address and phone, and the "
             "admission and discharge dates when the request is for a stay. The policy/group "
             "number and the group or company are written on the child's insurance card → "
             "«Claim details», without renewing the card. The date the symptoms began is not "
             "kept by the program; the doctor writes it by hand."),
            ("<b>الموافقة بدري، والإرسال للشركة:</b> لو خدمة على الكشف محتاجة موافقة في "
             "العقد، الكشف بيقول كده وفيه «اطلب الموافقة»؛ والحجز بيفتح الطلب لوحده "
             "ويقول للاستقبال. من «الموافقات» اطبع الاستمارة أو ابعتها لإيميل أو واتساب "
             "موافقات الشركة (بيتكتبوا في بيانات الجهة) — والرد بتسجّله إنت بالرقم "
             "والخطاب، البرنامج ما بيقراش «اتقبلت» لوحده.",
             "<b>Approval early, and sent to the payer:</b> when a service on a "
             "visit needs an approval under the contract, the visit says so with "
             "«Ask for the approval»; a booking opens the request by itself and "
             "tells the desk. From «Approvals» print the form or send it to the "
             "payer's approvals email or WhatsApp (set on the payer) — and you "
             "record the answer with its number and letter; the program never "
             "reads «approved» by itself."),
            ("<b>كارت التأمين والاستقبال:</b> في ملف الطفل (العيلة ← التأمين) الكارت فيه "
             "رقم العضوية وفئة الاشتراك وصاحب الاشتراك وصلته بالطفل وتاريخ الإصدار والانتهاء "
             "وصورته وش وضهر. حالة الكارت بتظهر جنب اسم الطفل عند الحجز وفي لوحة اليوم "
             "وعند الخزنة: ساري · هينتهي خلال ١٤ يوم · منتهي · عقد الشركة منتهي. ولو الكارت "
             "منتهي، الأهل بيدفعوا كاش عادي من غير أي قرار، والفاتورة بتستنى الكارت الجديد "
             "«المهلة» (٣٠ يوم، وبتتغير من الإعدادات). أول ما الكارت الجديد يتسجّل بتاريخ إصداره "
             "وصورته، كل فاتورة مستنية ويومها جوه مدة الكارت بتتحول للشركة لوحدها، والفرق بيروح "
             "رصيد في حساب الأسرة (ياخدوه كاش من «رد الرصيد» لو طلبوا). خصم الفئة النقدي بيتشال "
             "من الخدمة اللي الشركة بتغطيها، والخدمة اللي محتاجة موافقة بتستنى الموافقة، والفاتورة "
             "مش بتتحول لو هتعمل على الأهل فلوس. و«كاش نهائي» للي مش هيجددوا. الإقامة بتتحسب "
             "بيوم الدخول. وقايمة «كروت "
             "التأمين اللي هتنتهي» (من التقارير أو ملف الطفل) عشان تكلّم الأهل قبل الزيارة — "
             "ومنها «ذكّر الأهل» لأسرة واحدة، أو «ذكّر كل اللي في القايمة» (ما عدا اللي اتبعتلهم "
             "الأسبوع ده واللي ملهمش رقم): رسالة «تذكير بتجديد كارت التأمين» اللي بتتكتب في "
             "قوالب الرسايل، بالواتساب أو الـSMS زي باقي الرسايل، والصف بيكتب إمتى اتبعتت.",
             "<b>The insurance card and reception:</b> in the child's file (Family → "
             "Insurance) the card holds the membership number, the plan, the subscription "
             "holder and relation, the issue and expiry dates and its photo front and back. "
             "Its state shows beside the child's name at booking, on the day's board and at "
             "the till: valid · ends within 14 days · expired · payer's contract ended. With "
             "an expired card the family pays in cash with no decision asked, and the bill "
             "waits for the new card for the clinic's wait (30 days, changed in Settings). "
             "Once the new card is saved with its issue date and photo, every waiting bill "
             "whose day it covers turns into a contract bill by itself and the difference goes "
             "to the family's account (handed back from «Give back the balance» if they ask). "
             "The cash-category discount comes off what the payer covers, a line needing an "
             "approval waits for it, and a bill is never converted into a debt for the "
             "family. «Cash for good» is for a family that will not renew. A stay is judged "
             "on its first day. «Insurance cards running "
             "out» (from Reports or the child's file) is the list to call families from — "
             "and to message them: «Remind the family» for one, or «Remind everyone on the "
             "list» (except those reminded this week and those with no number), with the "
             "«Insurance card renewal reminder» template written under message templates, "
             "by WhatsApp or SMS like every other message; the row says when it went."),
            ("<b>الجهات</b> (تأمين/نادي/نقابة) وجدول التغطية لكل خدمة.",
             "<b>Payers</b> (insurer / club / syndicate) and the per-service "
             "benefits table."),
            ("الخصم اللي أخده العضو بيفضل <b>مستحقاً على الجهة</b>، وتطبع "
             "مطالبة بالفترة لكل جهة وتتابع تحصيلها.",
             "The member's discount stays <b>claimable from the payer</b>; "
             "print a per-period claim per payer and track its collection."),
            ("<b>عقد جديد من تاريخ</b>: من العقد القديم ← «نسخة جديدة» بالتواريخ "
             "الجديدة (وممكن «زوّد كل الأسعار بنسبة» في نفس الخطوة) — بيشتغل لوحده "
             "يوم ما يبدأ. على شاشة أسعاره: زيادة على خدمة أو قسم أو الكل مع "
             "التقريب، أو نزّل الشيت Excel وعدّله وارفعه؛ الاتنين بيوروك التغييرات "
             "(سعر اتغيّر، بقى متغطي، طلع من العقد) قبل الحفظ. التذكير قبل الانتهاء "
             "بعدد أيام من الإعدادات، والعقد اللي انتهى من غير تجديد وأعضاؤه "
             "كارتهم ساري بيتنبّه عليه بالأحمر.",
             "<b>A new contract from a date</b>: from the old contract → «new "
             "copy» with the new dates (optionally «raise every price by» in the "
             "same step) — it bills by itself from its first day. On its rates "
             "screen: a raise on a service, a category or everything with "
             "rounding, or download the Excel sheet, edit and upload it; both "
             "show the changes (price changed, now covered, out of the contract) "
             "before saving. The reminder comes the number of days set in "
             "Settings, and a contract that ended with no renewal while members "
             "still hold cards is flagged in red."),
            ("<b>الموافقة وخطابها</b>: الرد بيتسجّل برقمه ومعاه صورة الخطاب (PDF أو "
             "صورة). ولكل عقد سياسة للبند اللي مستني موافقة: «نعمل ونستنى» "
             "(الأسرة ما بتدفعش)، أو «الأسرة تدفع ونرجّع» — ولما الموافقة تيجي "
             "الفاتورة بتتغطّى واللي اتدفع زيادة بيروح لحساب المريض الدائن. "
             "الحالة العاجلة في الطوارئ عمرها ما بتدفع وهي مستنية. والدفعة "
             "المقدّمة المقترحة لكل قسم من الإعدادات (للكاش) ومن شروط العقد "
             "(للمؤمَّن عليه) بتظهر على شاشة الإقامة.",
             "<b>The approval and its letter</b>: the answer is recorded with "
             "its number and the letter's scan (PDF or image). Each contract "
             "chooses what happens while a line waits: «do it and wait» (the "
             "family does not pay), or «the family pays, refunded» — when the "
             "approval comes the bill is covered and what was overpaid goes to "
             "the patient account. An urgent emergency child never pays while "
             "it waits. The suggested deposit per department, from Settings "
             "(cash) and the contract's terms (members), shows on the stay."),
            ("<b>مكتب المطالبات</b>: أول شاشة المطالبات فيها كل جهة ودفعتها "
             "الجاية (من بعد آخر فترة اتطالب بيها لحد يوم الدورة في العقد) بزرار "
             "«اعمل المطالبة»، والمطالب بيه والمقبول والمدفوع فعلاً والمرفوض المفتوح. "
             "المطالبة فيها سطورها — كل بند بقسمه ورقم موافقته — وردّ الجهة بيتكتب "
             "على كل سطر: مقبول أو جزء أو مرفوض بسببه. المرفوض يا يتعاد تقديمه في "
             "مطالبة جديدة مربوطة بيه، يا نتنازل عنه بقرار — ومينفعش الاتنين. "
             "والمطالبة بتتنزل شيت Excel للجهة.",
             "<b>The claims desk</b>: the claims screen opens on each payer's "
             "next batch (from after its last claimed period to its contract's "
             "cycle day) with «Make the claim», and what was claimed, accepted, "
             "actually paid, and refused and still open. A claim carries its "
             "lines — each item with its department and approval number — and "
             "the payer's answer is written per line: accepted, part, or "
             "refused with the reason. A refusal is either resubmitted on a new "
             "claim tied to it, or written off by decision — never both. The "
             "claim downloads as an Excel sheet for the payer."),
            ("<b>تقييم كل جهة</b> (من المطالبات أو الجهات، أو «كل التقارير»): لكل "
             "شركة — صف واحد في جدول بالصفحات، واللي محتاجة انتباه فوق، وفلتر "
             "بكل كلمة («محتاجة انتباه»، «بتتأخر»، «بترفض كتير»…) بعددها، وبحث "
             "بالاسم في كل الصفحات، و«التفاصيل» تحت الصف: بتدفع بعد كام يوم فعلاً قصاد الأيام اللي في العقد، وكام مطالبة "
             "اتدفعت متأخر وكام عدّت ميعادها النهارده؛ ونسبة المرفوض من اللي ردّت "
             "عليه، وأكتر أسباب الرفض والخدمات والأقسام؛ والموافقات: كام اتطلبت "
             "واتقبلت واترفضت ولسه، وبترد في كام يوم. وكلمة بسيطة — «ملتزمة» أو "
             "«بتتأخر» أو «بترفض كتير» أو «موافقاتها بطيئة» — كل كلمة من رقم "
             "مكتوب جنبها، و«العدد قليل» لما المطالبات أقل من إنها تتحكم. ولو "
             "مساعد اللوحات شغال: «اقرا التقييم» — بيروح له أرقام وأسماء شركات "
             "وخدمات بس، من غير أي طفل.",
             "<b>Each payer's record</b> (from the claims or the payers screen, "
             "or «All reports»): one row per company, in pages, the ones "
             "that need attention on top, a filter for each word («Need "
             "attention», «Pay late», «Refuse a lot»…) with its count, a search "
             "by name across every page, and «Details» under the row — how many days it actually "
             "takes to pay against the days its contract gives, how many claims "
             "were paid late and how many are past their day now; the share "
             "refused of what it answered, with its top refusal reasons, "
             "services and departments; and approvals: asked, granted, refused, "
             "waiting, and the days it takes to answer. A plain word — «pays on "
             "time», «pays late», «refuses a lot», «slow to approve» — each from "
             "a figure printed beside it, and «too few to say» when there are "
             "not enough claims. With the boards' assistant on: «Read the "
             "record» — it is sent figures and the names of companies and "
             "services only, no child."),
            ("<b>مجموعات جوه العقد</b> (شاشة أسعار العقد ← «مجموعات جوه العقد»): "
             "اجمع أي خدمات تحت اسم من عندك — تختارها بالبحث أو تضيف فئة كاملة — "
             "ولكل مجموعة: الشركة بتغطي كام في المية، والأهل ياخدوا خصم كام في "
             "المية على اللي عليهم، أو الاتنين. «نقدي 10%» = الشركة 0 والأهل خصم "
             "10؛ «تعاقد 25%» = الشركة 25. الخدمة في مجموعة واحدة بس في العقد، "
             "والقاعدة اللي على الخدمة لوحدها بتغلب المجموعة، والمجموعة بتغلب "
             "الفئة. سطر الفاتورة بيقول من أنهي مجموعة وكام خصم الأهل، والمطالبة "
             "بتاخد نصيب الشركة بس. ونسبة الطبيب على السطر ده بتتحسب بعد خصم الأهل، "
             "إلا لو العقد مكتوب فيه «قبل الخصم» (اختيار تحت المجموعات). التجديد "
             "بينقل المجموعات، و«انسخ المجموعات من عقد تاني» بيجيبها من عقد تاني "
             "من غير ما يلمس اللي هنا.",
             "<b>Groups inside a contract</b> (the contract's rates screen → «Groups "
             "inside the contract»): gather any services under a name of your "
             "own — picked by search, or a whole category at once — and give "
             "each group what the payer covers in percent, the family's discount "
             "in percent on its own share, or both. «Cash 10%» is payer 0 and "
             "family 10; «contract 25%» is payer 25. A service is in one group of "
             "a contract at most; a rule for the service alone wins over its "
             "group, and a group wins over a category. The bill line says which "
             "group and the family's discount, and the claim takes the payer's "
             "share only. The doctor's share on such a line is worked out after "
             "the family's discount, unless the contract is set to «before the "
             "discount» (a choice under the groups). A renewal carries the "
             "groups, and «Copy the groups "
             "from another contract» brings another's in without touching what "
             "is here."),
            ("<b>نصيب الأسرة وسقوف الجهة</b> على شاشة أسعار العقد: مبلغ ثابت "
             "على الأسرة في كل فاتورة لكل قسم، وأقصى ما الجهة تدفعه في الفاتورة "
             "وفي ليلة السرير (الغرفة الخاصة فرقها على الأسرة)، والتحمّل وسقف "
             "السنة للعضو. كل سطر في الفاتورة بيقول ليه الأسرة بتدفعه، "
             "والمطالبة بتاخد اللي على الجهة بعد الشروط دي بس.",
             "<b>Family share and payer ceilings</b> on the contract's rates "
             "screen: a fixed family share per bill in each department, the "
             "most the payer pays per bill and per bed night (a private room's "
             "difference is the family's), and the member's yearly deductible "
             "and ceiling. Each bill line says why the family pays it, and "
             "the claim takes only what the payer owes after these terms."),
            ("<b>حساب المريض الدائن</b>: الدفعة المقدّمة للإقامة، أو فلوس "
             "أكتر من خطة الأسنان، بتتحفظ على حساب المريض (من ملفه ← "
             "الحسابات، أو من صفحة الإقامة). منه تتسدّد فواتيره بزرار "
             "«سداد من الرصيد»، واللي يفضل يترد له. النقدي بيدخل الوردية، "
             "والسداد من الرصيد ما بيتعدّش في الدرج تاني. مفعّل تلقائي في "
             "المستشفى والأسنان، ويتفتح أو يتقفل من السياسات.",
             "<b>Patient account</b>: a stay deposit, or more than a dental "
             "plan's bill, is held on the patient's account (patient file → "
             "finance, or the stay's page). It pays their bills with «Pay "
             "from account», and what is left is handed back. Cash enters "
             "the shift; paying from the account is not counted in the "
             "drawer again. On by itself for a hospital or a dental clinic, "
             "and switched in the policies."),
        ],
    },
    {
        "key": "books",
        "module": "finance",
        "capability": "finance_manage",
        "icon": "journal-text",
        "title": ("الدفاتر والإقفال", "Ledgers & closing"),
        "lines": [
            ("<b>المصروفات والمستحقات</b> للموردين، و<b>اليومية</b> وقائمة "
             "الدخل والميزان.",
             "<b>Expenses and payables</b> to suppliers, plus the "
             "<b>journal</b>, the income statement and the trial balance."),
            ("<b>كشف حساب الطبيب</b>: اختر الطبيب والفترة → نصيبه من كل "
             "الفواتير، مع خيار «المدفوعة فقط» للتسوية على المُحصّل.",
             "<b>Doctor statement</b>: pick a doctor and a period → their "
             "share across every invoice, with \"paid only\" to settle on what "
             "was actually collected."),
            ("<b>شكل الفاتورة</b>: فوق البنود <b>ملخّص</b> بأقسام الفاتورة "
             "— الإقامة كذا، العمليات كذا، الأدوية كذا — وتحته التفاصيل. "
             "ولو الفاتورة على أكتر من يوم (إقامة داخلي مثلاً) التفاصيل "
             "بتتقسّم <b>باليوم</b> جوّه كل قسم، لأن كل بند بقى شايل تاريخ "
             "شغله مش تاريخ الفاتورة. وقايمة الفواتير فيها فلتر "
             "<b>داخلي/خارجي</b>.",
             "<b>The shape of a bill</b>: a <b>summary</b> by bill section "
             "above the lines — accommodation, surgery, medicines — with the "
             "detail below it. When the bill covers more than one day (a "
             "stay), the detail is grouped <b>by day</b> inside each section, "
             "because every line now carries the day its work was done rather "
             "than the day of the bill. The invoice list has an "
             "<b>inpatient / outpatient</b> filter."),
            ("<b>الفترات المالية</b>: إقفال الفترة يمنع التعديل عليها بأثر "
             "رجعي، و<b>الإقفال اليومي</b> بيربط التحصيل بالخزنة.",
             "<b>Accounting periods</b>: closing one blocks retroactive edits, "
             "and the <b>end-of-day</b> ties collections to the till."),
            ("<b>تعديلات قبل القفل</b> (الحسابات ← القيود، وجنب كل فترة مفتوحة): "
             "كل تعديل على فاتورة أو مصروف والشهر لسه مفتوح — مين وإمتى وكان كام "
             "وبقى كام. الدفتر فيه قيد واحد لكل مستند والتقارير ما بتتغيّرش؛ "
             "تعديلات نفس اليوم (الفاتورة وهي لسه بتتعمل) متخبية إلا لو طلبتها. "
             "المستشفى تقدر من الإعدادات ← السياسات تختار «الدفتر الكامل»: كل "
             "تعديل قيد عكسي بتاريخه القديم وقيد جديد، في دفتر منفصل بيتنزّل ملف.",
             "<b>Changes before closing</b> (Accounts → journal, and beside each "
             "open period): every change to a bill or expense while its month is "
             "open — who, when, from how much to how much. The ledger keeps one "
             "entry per document and the reports do not move; same-day changes "
             "(a bill still being made) are folded away unless asked for. A "
             "hospital may choose «full book» in Settings → policies: each change "
             "as a reversal on its old date and a new entry, in a separate book "
             "downloadable as a file."),
            ("<b>الفاتورة الإلكترونية (مصلحة الضرائب)</b>: فعّل الربط من "
             "الإعدادات، حوّل الفاتورة لفاتورة ضريبية، وتابع حالتها (مقبولة/"
             "مرفوضة) بالـUUID. فيه وضع تجريبي بدون اعتمادات.",
             "<b>Egyptian e-invoicing</b>: enable it in Settings, turn an "
             "invoice into a tax invoice and follow its status "
             "(accepted/rejected) with the UUID. A demo mode runs without "
             "credentials."),
        ],
    },
    {
        "key": "treasury",
        "module": "finance",
        "capability": "treasury_move",
        "icon": "safe",
        "title": ("الخزن والتحويلات", "Tills & transfers"),
        "lines": [
            ("<b>الخزن والحسابات</b>: كشف حركة لكل خزنة، إيداع وسحب وتحويل بين "
             "الخزن.",
             "<b>Tills and accounts</b>: a movement statement per till, with "
             "deposits, withdrawals and transfers between them."),
            ("<b>العدّ والتسوية</b>: تعدّ الدرج وتقارن بالمتوقع. تسوية الفرق "
             "نفسها صلاحية منفصلة للمدير — اللي بيعدّ مش هو اللي بيمسح العجز.",
             "<b>Counting and reconciliation</b>: count the drawer against "
             "what is expected. Writing off the difference is a separate "
             "admin-only capability — whoever counts the drawer is not the one "
             "who erases a shortage."),
        ],
    },
    {
        "key": "reports",
        "module": "reports",
        "icon": "bar-chart-line",
        "title": ("التقارير", "Reports"),
        "lines": [
            ("<b>تصدير الأرقام لـ BigQuery</b> (التقارير ← «تصدير الأرقام لـ BigQuery»، "
             "للمدير بس): لمجموعة فروع عايزة تحلّل في BigQuery. <u>مقفول</u> لحد ما "
             "المدير يكتب مرجع قرار المستشفى ومرجع الرأي القانوني. بعدها بينزّل ملف "
             "zip لفترة: أرقام لكل يوم بس (الكشوفات، الملفات الجديدة، المواعيد، "
             "التشخيصات بفصل ICD، الجرعات، الفلوس، والدخول والخروج في المستشفى) — من "
             "غير أسماء ولا أرقام ملفات، وأي عدد ناس أقل من الحد بيطلع محجوب. "
             "البرنامج مش بيبعت حاجة؛ الملف فيه طريقة تحميله بـ bq load.",
             "<b>Counts export for BigQuery</b> (Reports → «Counts export for "
             "BigQuery», administrator only): for a group of branches that "
             "analyses in BigQuery. <u>Shut</u> until the administrator records "
             "the hospital's decision reference and the legal opinion "
             "reference. Then a zip for a period: only counts per day (visits, "
             "new files, bookings, diagnoses by ICD chapter, doses, money, and "
             "admissions and discharges in a hospital) — no names, no file "
             "numbers, and any count of people under the threshold is held "
             "back. The program sends nothing; the file says how to load it "
             "with bq load."),
            ("<b>جودة البيانات</b> (التقارير ← «جودة البيانات»): درجة من 0 لـ 100 لكل قسم شغال "
             "عندك (ملف المريض، العيادات، التطعيمات، والطوارئ لو شغالة) ودرجة كلية: ملف المريض "
             "وزنه 30 والباقي على الأقسام بنسبة شغلها آخر 3 شهور. كل فحص بيقول كام سجل محتاج "
             "يتصلّح من كام — زي «كشف مقفول من غير تشخيص» أو «جرعة من غير رقم تشغيلة» أو «ملفات "
             "شكلها مكررة» — و«إصلاح» بيفتح السجلات دي، وكل سجل بيفتح في مكانه وإنت اللي بتصلّحه، "
             "و«شيت إكسيل» بينزّلها. الدرجة بتتسجّل كل يوم وبيظهر منحنى آخر 120 يوم. المدير بيغيّر "
             "وزن أي فحص من تحت.",
             "<b>Data quality</b> (Reports → «Data quality»): a score from 0 to 100 for each "
             "department you run (patient file, clinics, vaccinations, and emergency where it "
             "runs) and overall: the patient file weighs 30 and the rest is shared by each "
             "department's work over the last 3 months. Each check says how many records need "
             "fixing out of how many — «completed visit without a diagnosis», «dose without a "
             "lot number», «files that look duplicated» — and «Fix» opens them, each where it "
             "is fixed by a person; «Excel sheet» downloads them. The score is kept daily with "
             "a 120-day line. The administrator changes any check's weight at the bottom."),
            ("<b>أنماط المرضى</b> (التقارير ← «أنماط المرضى»): أربع قوايم من سجلات العيادة، "
             "وجنب كل سطر السبب: <b>مين غالباً مش هييجي</b> الأسبوع ده (غاب مرتين أو تلت "
             "مواعيده، أو اليوم والوقت بيغيبوا فيه أكتر، ولو لسه ما اتبعتلوش تذكير) — للتذكير "
             "أو المكالمة وملء الميعاد؛ <b>السلاسل والبرامج اللي هتقع</b> (اتأخر في الجرعة "
             "اللي قبلها أو ملوش تليفون، أو برنامج من غير جلسة 21 يوم)؛ <b>دايماً في الطوارئ</b> "
             "(3 مرات في 90 يوم، وبيبان كمان عدد في رأس شاشة الكشف للطبيب)؛ و<b>الموسم</b>: الشهر "
             "الجاي في السنين اللي فاتت بعدد الزيارات والتشخيصات والأدوية الأكتر، للمخزن "
             "وجدول الأطباء. البرنامج ما بيسجّلش حاجة منهم — قوايم لحد يتصرّف.",
             "<b>Patient patterns</b> (Reports → «Patient patterns»): four lists from the "
             "clinic's records, each line with its reason: <b>who will probably not come</b> "
             "this week (missed twice or a third of their appointments, or a day and time "
             "missed more, and whether the reminder went) — for a reminder or a call and to "
             "fill the slot; <b>series and programmes about to drop</b> (late on the dose "
             "before or no phone, or a programme with no session in 21 days); <b>emergency "
             "regulars</b> (3 in 90 days, also a count at the top of the visit screen for "
             "the doctor); and <b>the season</b>: next month in the years before, with the "
             "visits, diagnoses and medicines most written, for the store and the doctors' "
             "schedule. The program records none of it — lists for a person to act on."),
            ("<b>كل التقارير في صفحة واحدة:</b> شاشة التقارير فيها تقاريرها وتقارير "
             "الأقسام (الإحالات، زمن المعمل والأشعة، الصيدلية، العمليات، رضا المرضى…) "
             "متقسمة مالية وطبية وتشغيل وجودة، وكل واحد بيشوف اللي يقدر يفتحه بس. "
             "اكتب كلمة في خانة البحث (أو اضغط /) تلاقي التقرير، والنجمة بتحطه في "
             "«المفضلة» فوق — ليك لوحدك ومن أي جهاز.",
             "<b>All reports on one page:</b> the reports screen lists its own "
             "reports and the departments' (referrals, lab and imaging turnaround, "
             "pharmacy, theatres, patient satisfaction…), grouped as finance, medical, "
             "operations and quality, each shown only to whoever may open it. Type a "
             "word in the search box (or press /) to find a report, and the star puts "
             "it under «Starred» at the top — yours alone, on any computer."),
            ("<b>منشئ التقارير:</b> من «كل التقارير» ← «منشئ التقارير». اختار المصدر "
             "(الزيارات، التشخيصات، الأدوية، الحجوزات، الفواتير، الخدمات المفوترة، التحاليل "
             "والأشعة، التطعيمات، الرسايل، الإحالات، حركة المخزون — كل واحد بصلاحية مديوله) والفترة، "
             "وتعدّ إيه أو تجمع إيه، وقسّمه بالشهر أو الطبيب أو جهة الدفع أو السن. «قارن "
             "الفترة بـ» بتحط الفترة جنب اللي قبلها أو نفس التواريخ السنة اللي فاتت (أول "
             "٦ شهور السنة دي قصاد اللي فاتت شهر بشهر)، و«جنب بعض بـ» بتحط طبيب جنب طبيب أو "
             "نقدي جنب تعاقد أو شركة جنب شركة. وللسن والمبالغ فيه إحصاء وصفي: المتوسط "
             "والوسيط والانحراف المعياري. الأرقام مجمّعة من غير أسماء، والفلوس بصلاحية "
             "المالية بس. وتقدر تصدّره Excel وتحفظه لنفسك أو لزمايلك. والتقرير المحفوظ ممكن «يتبعت لوحده» "
             "كل أسبوع أو شهر على الإيميل أو الواتساب: آخر فترة كاملة (الأسبوع من السبت للجمعة، أو "
             "الشهر اللي فات) بصلاحياتك، رسالة قصيرة ومعاها ملف Excel، وكل فترة بتتبعت مرة واحدة.",
             "<b>Report builder:</b> from «All reports» → «Report builder». Pick the source "
             "(visits, diagnoses, medicines, bookings, bills, billed services, tests and imaging, "
             "vaccinations, messages, referrals, stock movements — each with its module's "
             "rights) and the period, "
             "what to count or add up, and split it by month, doctor, payer or age. «Compare "
             "the period with» puts it beside the period before or the same dates last year "
             "(this year's first six months against last year's, month by month), and «side "
             "by side by» puts doctor beside doctor, cash beside contracts or payer beside "
             "payer. Ages and amounts have descriptive statistics: mean, median and standard "
             "deviation. Figures are totals without names, and money needs the finance "
             "rights. Export it to Excel and save it for yourself or your colleagues. A saved "
             "report can «send itself» every week or month by email or WhatsApp: the last "
             "complete period (the week Saturday to Friday, or last month) with your rights, "
             "a short message and an Excel file, each period once."),
            ("<b>اسأل التقارير:</b> لو الذكاء الاصطناعي شغال و«اسأل التقارير» متشغّلة من "
             "الإعدادات، فوق منشئ التقارير فيه خانة تكتب فيها سؤالك بالكلام («إيرادات كل دكتور "
             "الشهر ده قصاد اللي فات»، «أكتر التشخيصات تحت سنتين»). التقرير بيطلع بإعداداته، "
             "فتشوف فهم إيه وتعدّل وتحفظ. اللي بيروح للذكاء الاصطناعي سؤالك وأسماء الخانات بس، "
             "وأسماء الدكاترة والشركات اللي في السؤال بتتطابق جوه البرنامج. و«اشرح النتيجة» "
             "بيبعت الجدول بأرقامه والدكاترة بأكواد.",
             "<b>Ask the reports:</b> with the assistant set up and «Ask the reports» on "
             "in Settings, the report builder has a box for a question in words («each "
             "doctor's revenue this month against last», «the commonest diagnoses under "
             "two»). The report comes out with its settings, so you see what was "
             "understood, change it and save it. Only your question and the builder's "
             "words go to the assistant; doctors and payers named in the question are "
             "matched inside the program. «Explain the result» sends the table's "
             "figures, doctors as codes."),
            ("<b>الأداء</b> (التقارير ← الأداء، أو تبويب «الأداء» جنب اللوحة الطبية): لكل نوع "
             "زيارة عددها، ومدة الكشف قصاد الوقت المحجوز له، وأقصر وأطول كشف، وكام واحد عدّى "
             "المحجوز؛ والزيارات يوم بيوم؛ ويوم الطبيب: وقت مع الأطفال ووقت بينهم؛ والنهارده: "
             "كل طبيب هيخلص اللي مستنيين حوالي الساعة كام (تقدير). وفلتر بالطبيب، وأزرار المدة "
             "(النهارده، امبارح، ٧ و٣٠ يوم…) — ونفس الأزرار بقت في باقي اللوحات. الإيراد بنوع "
             "الزيارة بصلاحية المالية بس. ولو المستشفى شغال، تبويب لكل قسم شغال: الطوارئ، "
             "والأقسام الداخلية (الدخول والإقامة والإشغال)، والعمليات، والمعمل والأشعة (الطلبات "
             "وزمن النتيجة)، والصيدلية، والمخزن (قيمته دلوقتي واللي قرّب يخلص)، والبرامج، والإسعاف. "
             "الصفحة مش ترتيب للدكاترة بالسرعة.",
             "<b>Performance</b> (Reports → Performance, or the «Performance» tab beside the "
             "medical board): for each visit type, how many, the consultation time against the "
             "time booked for it, the shortest and longest, and how many ran over; visits day "
             "by day; the doctor's day, time with children and time between; and today, about "
             "when each doctor will be done with who is waiting (an estimate). A doctor filter "
             "and period buttons (today, yesterday, 7 and 30 days…) — the same buttons are now "
             "on the other boards. Revenue by visit type needs the finance rights. With hospital "
             "departments running, a tab for each: emergency, inpatient units (admissions, stay, "
             "occupancy), theatres, laboratory and imaging (orders and turnaround), pharmacy, the "
             "store (its value now and what is running low), programmes and the ambulance. The "
             "page is not a ranking of doctors by speed."),
            ("<b>مؤشرات التطعيمات</b> (الأداء ← تبويب «التطعيمات»): الجرعات اللي اتدّت قصاد نفس "
             "الفترة السنة اللي فاتت، و«الرجوع للجرعة الجاية» (من الجرعات اللي ميعادها استحق في "
             "الفترة من جدول الماركة وتاريخ الميلاد، كام اتدّت خلال 30 يوم)، و«الالتزام بالميعاد» "
             "(خلال 14 يوم)، و«إكمال السلسلة» (اللي بدأوا من 6–12 شهر وخلّصوا)، و«التذكير اللي جاب "
             "نتيجة» (اتبعتله تذكير وجه خلال 14 يوم). كل رقم جنبه هدف يتلوّن أخضر لو وصله، والمدير "
             "بيغيّر الأهداف من «الأهداف»، وتحت جدول آخر 12 شهر. وفي تبويب «البرامج»: الانتظار لأول "
             "جلسة، واللي وقفوا بعد أول 3 جلسات، والدورات اللي اتدّت من المخططة.",
             "<b>Vaccination indicators</b> (Performance → «Vaccinations» tab): doses given against "
             "the same period last year, «back for the next dose» (of the next doses due in the "
             "period by the brand's schedule and the date of birth, how many were given within 30 "
             "days), «on time» (within 14 days), «series completed» (started 6–12 months ago and "
             "finished) and «reminders that worked» (reminded and came within 14 days). Each has a "
             "target, green when met; the administrator sets them under «Targets»; a 12-month table "
             "below. The «Programmes» tab adds the wait for the first session, the children who "
             "stopped after the first 3 sessions, and the cycles given of those planned."),
            ("<b>الوفيات قصاد المتوقع</b> (مؤشرات المستشفى ← «الوفيات قصاد المتوقع»، بس مع العناية أو "
             "الحضانة): البرنامج ما فيهوش أي مقياس خطورة جاهز. اللي ماسك «مقاييس الخطورة» بيدخّل المقياس "
             "من ورقته الأصلية: القراءات، والمعاملات أو جدول النقط، ونافذة الوقت، وقيمة القراءة اللي ما "
             "اتقاستش زي ما الورقة بتقول، والمصدر، وصاحب الحق والإذن، وأمثلة محسوبة من الورقة أو الآلة "
             "الحاسبة الرسمية. المقياس ما يشتغلش إلا لو حسب كل الأمثلة صح وشخص بالاسم اعتمده، والنسخة "
             "المعتمدة بتتقفل (التغيير نسخة جديدة). كل مقياس مكتوب لوحدة واحدة (PIM3 للعناية، وSNAPPE-II "
             "وCRIB-II للحضّانات) وما بيتعرضش على التانية، ومعاه «ينفع لمين» من الورقة (زي الوزن أو أسابيع "
             "الحمل). الوحدة بتضيف مقاييسها من يوم معيّن وتوقّف أي واحد لوحده، والطبيب بيلاقي في صفحة "
             "الإقامة كارت لكل مقياس جوه نافذة الوقت — نتيجتين منفصلتين ما بيتجمعوش، والطفل اللي برّه الفئة "
             "«مش قابل للحساب» مع السبب. اللوحة، مقياس واحد في المرة: آخر ١٢ شهر مع بعض — الأطفال، والوفيات "
             "الفعلية والمتوقعة، وSMR بفاصل الثقة ٩٥٪، ورسم VLAD، والمجموعات لما العدد يكفي. ده تقييم "
             "للقسم كله مع الوقت، مش حكم على طبيب ولا تنبؤ بمصير طفل.",
             "<b>Deaths against expected</b> (Hospital indicators → «Deaths against expected», only "
             "with intensive or neonatal care): the program ships no severity score. Whoever holds "
             "«Severity scores» enters one from its original paper: the readings, the coefficients or "
             "points table, the time window, the value an unmeasured reading takes as the paper says, "
             "the source, the rights holder and permission, and worked examples from the paper or the "
             "official calculator. A score runs only when it reproduces every example and a named "
             "person approved it, and an approved version is locked (a change is a new version). Each "
             "score is written for one unit (PIM3 for intensive care, SNAPPE-II and CRIB-II for the "
             "incubators) and is not offered to the other, with «applies to» from the paper (such as "
             "birth weight or weeks of gestation). A unit adds its scores from a given day and stops "
             "any one on its own; the doctor finds a card for each score on the stay page within the "
             "window — separate results, never added, and a child outside the group is «not "
             "computable», with the reason. The board, one score at a time: the last 12 months together — children, actual "
             "and expected deaths, SMR with its 95% interval, the VLAD line, and groups when there are "
             "enough. It assesses the whole unit over time, not a doctor, and predicts no child's "
             "outcome."),
            ("<b>مؤشرات المستشفى</b> (التقارير ← مؤشرات المستشفى) — بتظهر بس لو عندك قسم "
             "من الأقسام دي شغال، وكل جزء مع قسمه: <b>الطوارئ</b> — من الوصول للفرز، ومن الوصول "
             "للطبيب، ومدة البقاء (الوسيط)، واللي مشي قبل ما يتشاف، واللي رجع خلال ٧٢ ساعة؛ و«الطبيب "
             "شافه» بيتسجّل بزرار «الطبيب شاف الطفل» في صفحة الحضور، أو لوحده من أول أمر يكتبه "
             "الطبيب. <b>العمليات</b> — الوقت المستخدم من المحجوز، وأول عملية في اليوم في ميعادها، "
             "والوقت بين عملية والتانية، والإلغاء والتأجيل وأسبابهم. <b>العناية والحضانة</b> — "
             "اللي رجعوا خلال ٤٨ ساعة من الخروج. <b>السلامة</b> — السقوط وقرح الفراش وأخطاء "
             "الأدوية اللي وصلت للطفل لكل ١٠٠٠ يوم إقامة، من البلاغات زي ما اتكتبت. "
             "<b>الإيراد والتكلفة لكل يوم إقامة ولكل حالة</b> (لصاحب صلاحية الحسابات بس) — إيراد "
             "كل قسم وتكلفته المباشرة من مراكز التكلفة، على أيام الإقامة وعلى عدد الحالات؛ "
             "والمصاريف المشتركة زي الإيجار بتتقال لوحدها، مش بتتوزع. أرقام مش "
             "أحكام، وجنب كل رقم نفس المدة اللي قبلها.",
             "<b>Hospital indicators</b> (Reports → Hospital indicators) — shown only "
             "with one of these departments running, each part with its own: "
             "<b>Emergency</b> — arrival to triage, arrival to doctor and length of stay "
             "(medians), left unseen, back within 72 hours; «seen by a doctor» is "
             "recorded by «Doctor has seen the child» on the attendance, or by itself "
             "from the doctor's first order. <b>Theatres</b> — time used of time booked, "
             "the first case of the day on time, changeover between cases, and "
             "cancellations and postponements with their reasons. <b>ICU and NICU</b> — "
             "back within 48 hours of leaving. <b>Safety</b> — falls, pressure injuries "
             "and medication errors reaching the child per 1000 bed days, from the "
             "reports as filed. <b>Revenue and cost per bed day and per case</b> "
             "(finance rights only) — each unit's revenue and direct cost from the "
             "cost centres, over its bed days and its cases; shared costs such as "
             "the rent are stated on their own, not spread. Numbers, not "
             "judgements, each beside the stretch before."),
            ("<b>لوحة الاستهلاك</b> (التقارير ← الاستهلاك): استهلكنا أد إيه "
             "وبكام في أي فترة، جنب نفس المدة اللي قبلها — المخزن كله (حسب "
             "القسم والمخزن ونوع الصنف)، والأدوية، ومستهلكات المعمل (وتكلفة كل "
             "تحليل قدام سعره)، والذكاء الاصطناعي بالمكالمات والتوكنز. الهالك "
             "لوحده، والصرف اللي من غير تكلفة متقال.",
             "<b>Consumption board</b> (Reports → Consumption): how much was "
             "used and what it cost over any period, beside the same stretch "
             "before — the whole store (by department, warehouse and item "
             "type), medicines, lab consumables (each test's cost against its "
             "price), and the AI assistant in calls and tokens. Waste is apart, "
             "and issues recorded without a cost are said."),
            ("<b>مالية</b>: الدخل، أعمار الديون، الخصومات، الضريبة، الميزان، "
             "والميزانية.",
             "<b>Financial</b>: income, AR ageing, discounts, VAT, trial "
             "balance and balance sheet."),
            ("<b>مراكز التكلفة</b>: كل قسم بإيراده ومصروفه المباشر والباقي "
             "منه. الإيراد بيروح لقسمه لوحده من مكان ما الفاتورة جت، والمصروف "
             "بتختار قسمه وإنت بتسجّله، ولو ما اخترتش بيبقى مشترك في سطر "
             "لوحده. والمجموع هو نفس صافي قائمة الدخل.",
             "<b>Cost centres</b>: each part of the clinic with its revenue, "
             "its direct costs and what is left. Revenue reaches its centre by "
             "itself from where the bill came from; an expense takes the "
             "centre you choose when you record it, and with none it is shared, "
             "on a line of its own. The total is the income statement's net."),
            ("<b>تشغيلية وطبية</b>: أداء العيادة، الأطباء والموظفين، المخزون، "
             "والتطعيمات.",
             "<b>Operational and clinical</b>: clinic performance, doctors and "
             "staff, inventory and vaccinations."),
            ("كل تقرير <b>بيطبع على A4</b> بترويسة العيادة وبيتصدّر "
             "Excel/CSV.",
             "Every report <b>prints on A4</b> with the clinic letterhead and "
             "exports to Excel/CSV."),
        ],
    },
    {
        "key": "ai",
        "module": "ai",
        "icon": "robot",
        "title": ("المساعد الذكي", "The AI assistant"),
        "lines": [
            ("<b>داخل الزيارة</b>: تلخيص الزيارة، اقتراح جرعة، ومساعدة "
             "تشخيصية — اقتراح بيراجعه الطبيب، مش قرار.",
             "<b>Inside the visit</b>: summarise the visit, suggest a dose, "
             "help with a differential — a suggestion the doctor reviews, not "
             "a decision."),
            ("<b>البحث في ملفات المرضى</b> بسؤال عادي — الإجابة بتتبني من "
             "السجلات نفسها، مش من معلومات الموديل.",
             "<b>Search the patient records</b> in plain language — the answer "
             "is built from the records themselves, not from the model's own "
             "knowledge."),
            ("<b>عداد الاستهلاك</b> بيوضّح كل ميزة استهلكت قد إيه. بيتسجّل "
             "العدّ بس — لا نص المحادثة ولا بيانات المريض.",
             "<b>A usage meter</b> shows what each feature consumed. Only the "
             "counts are stored — never the conversation text or patient "
             "data."),
        ],
    },
    {
        "key": "messages",
        "module": "messages",
        "icon": "whatsapp",
        "title": ("خدمة عملاء المرضى", "Patient Care"),
        "lines": [
            ("<b>في صندوق الرسايل:</b> البحث بيدوّر في كل رسايل كل محادثة مهما كانت قديمة "
             "وبيوري الجملة اللي فيها الكلمة. وتحت الرد «ابعت صورة أو ملف» — صورة أو PDF "
             "على واتساب، وبيتحفظ في ملف الطفل. و<b>اللي علّق على صفحة فيسبوك</b> وبعدين رديت "
             "عليه رد خاص، لو كتب على ماسنجر بيوصل في نفس المحادثة، ولو كان كاتب قبل كده "
             "الاتنين بيبقوا شخص واحد. و<b>مواعيد مختلفة لأيام معيّنة</b> (الجمعة مثلاً) من "
             "«الردود الجاهزة» تحت مواعيد العمل. و<b>الأم اللي بتكتب عن أكتر من طفل</b> من نفس الرقم "
             "بقت صف واحد بأسامي الإخوات، ومحادثة واحدة جنب كل رسالة اسم الطفل، و«اترد عليها» "
             "بيقفلها للكل.",
             "<b>In the inbox:</b> search reads every message of every conversation, "
             "however old, and shows the line with the word. Under the reply, «Send a "
             "picture or a file» — an image or a PDF on WhatsApp, kept on the child's "
             "file. <b>Someone who commented on the Facebook page</b> and got a private "
             "reply lands in the same conversation when they write on Messenger, and if "
             "they wrote before the two become one person. <b>Different hours on some "
             "days</b> (Friday, say) under the working hours in «Quick replies». <b>A mother "
             "writing about more than one child</b> from one number is one row with the "
             "siblings' names, one chat with each message's child named, and «answered» "
             "closes it for all of them."),
            ("<b>التقييم بعد كل خدمة، مش بعد الكشف بس:</b> بعد الخروج من "
             "الداخلي والحضّانات والطوارئ الأهل بيوصلهم تقييم بتلات نواحي — "
             "الطبية والخدمية والمالية — ومرة واحدة في الأسبوع بالكتير. "
             "ولو ناحية نجمتين أو أقل بتوصل لصندوق الرسايل كشكوى. وما بيتبعتش "
             "أبداً بعد وفاة أو تحويل. <b>والخروج على المسؤولية</b> بيتسأل "
             "فيه «ماشيين ليه؟» بضغطة، والقايمة بتتعدّل من القوايم.",
             "<b>A rating after every service, not only after a visit:</b> "
             "after leaving the ward, the NICU or emergency the family is "
             "sent a survey on three sides — medical, service and money — at "
             "most once a week. A side rated two stars or less reaches the "
             "inbox as a complaint. It is never sent after a death or a "
             "transfer. <b>Leaving against advice</b> asks \"why?\" in one "
             "tap, from a list the clinic edits."),
            ("<b>الشكاوى برقم ومتابعة:</b> أي حد شغال يسجّل شكوى من زرار "
             "«سجّل شكوى» فوق، ويدّي العميل رقمها — أو يطبع الاستمارة الفاضية، "
             "أو يبعتله لينك يكتبها بنفسه. الشكوى بتروح لخدمة العملاء "
             "(صلاحية «متابعة الشكاوى»): يكلّموه، ويكتبوا لقينا إيه وعملنا إيه "
             "وقلناله إيه، والرد بيوصله ومعاه لينك يقيّم الحل — لو قال ما "
             "نفعش بتتفتح تاني لوحدها. والشكوى اللي عدّت مواعيد سياسة "
             "المستشفى بتظهر متأخرة (معيار PCC.16).",
             "<b>Complaints with a number and follow-up:</b> anyone on the "
             "staff logs one from the «Log a complaint» button at the top "
             "and hands the family its number — or prints the blank form, or "
             "sends them a link to write it themselves. It goes to customer "
             "service (the «Handle complaints» permission): they contact the "
             "family, write what was found, what was done and what they were "
             "told, and the answer reaches the family with a link to rate it "
             "— a low rating reopens it by itself. A complaint past the "
             "hospital's policy timeframes shows as late (PCC.16)."),
            ("<b>تسجيل الشكوى صح:</b> دوّر على الطفل بالاسم أو رقم الملف أو التليفون، "
             "وأرقام الملف بتظهر (الأم، الأب، رقم الطفل) — الرد بيروح على اللي تختاره، و«رقم "
             "تاني» بيسأل ليه. «مين قدّمها» لو مش الأهل: الطفل، قريب، زائر، موظف، أو جهة — "
             "والاقتراح ممكن ييجي من موظف أو زائر من غير ملف. وتقدر تختار الزيارة اللي "
             "الكلام عنها، والموظف اللي الشكوى أو الشكر عنه، والتصنيف (السبعة المعروفين "
             "عالمياً: السلامة، الجودة، المكان، الإجراءات، الاستماع، التواصل، الاحترام). "
             "وفي الحالة: السبب الجذري، و«اتكررت قبل كده؟».",
             "<b>Logging a complaint properly:</b> search for the child by name, file "
             "number or phone, and the file's numbers appear (mother, father, the child's "
             "own) — the answer goes to the one you pick, and «Another number» asks why. "
             "«Brought by» when it is not the family: the child, a relative, a visitor, a "
             "staff member or an organisation — a suggestion can come from staff or a "
             "visitor with no file. You can pick the visit it is about, the staff member "
             "complained of or thanked, and the category (the seven used worldwide: "
             "safety, quality, place, processes, listening, communication, respect). On "
             "the case: the root cause, and «Has this happened before?»."),
            ("<b>الاقتراح ليه طريقه:</b> مسؤول يدرسه ويقرر خلال مواعيد العيادة — «هيتنفذ» "
             "وإيه اللي هيتعمل ولحد إمتى، أو «مش هيتنفذ» والسبب — وصاحبه بيوصله القرار "
             "على الواتساب، وبعدين «اتنفذ» بإيه اللي اتعمل فعلاً.",
             "<b>A suggestion has its own road:</b> someone studies it and decides within "
             "the clinic's timeframe — «Will be done», what and by when, or «Will not be "
             "done» and why — whoever made it gets the decision on WhatsApp, and then "
             "«Done» with what was actually done."),
            ("<b>لوحة الشكاوى والاقتراحات</b> (الشكاوى ← «لوحة الشكاوى والاقتراحات»): فترة "
             "تختارها قصاد اللي قبلها — العدد بالنوع، والشكاوى لكل ١٠٠٠ زيارة، أسبوع "
             "بأسبوع، عن إيه والسبب، وكل قسم جنب رضا الاستبيان بتاعه، ووصلت إزاي والدرجة، "
             "والاقتراحات (اتقدم، اتقبل، اتنفذ)، والموظفين بالعدد بس، والأسر اللي اشتكت "
             "أكتر من مرة. كل رقم بيفتح الحالات اللي وراه.",
             "<b>Complaints and suggestions board</b> (Complaints → «Complaints and "
             "suggestions board»): a period you choose against the one before — the count "
             "by kind, complaints per 1,000 visits, week by week, what about and why, each "
             "department beside its survey satisfaction, how they came and how serious, "
             "the suggestions (received, accepted, done), staff by count only, and families "
             "who complained more than once. Every number opens the cases behind it."),
            ("<b>استبيان بيمشي ورا الإجابات:</b> من «محرّر الاستبيان» ← «الأسئلة "
             "والقفزات» تضيف أسئلة المؤسسة وترتّبها، وعلى كل إجابة تقول «روح "
             "لسؤال كذا» أو «اخلص». السؤال الفرعي ما بيظهرش غير لما إجابة تودّي "
             "عليه، والعيلة بتشوف سؤال واحد في كل شاشة. وفي الآخر شاشة شكر "
             "بلوجو المؤسسة ولونها: اللي قيّم وحش بيتقاله «هنكلّمك». ولو حاطط "
             "لينك تقييم جوجل في محرّر الاستبيان، زرار «قيّمنا على جوجل» بيظهر "
             "لكل اللي قيّم، مش للراضيين بس — جوجل بيمنع إنك تطلب التقييم من "
             "الراضيين بس. واللي كتب رأيه، الزرار بيبقى «انسخ رأيك وقيّمنا على "
             "جوجل»: رأيه بيتنسخ ويلزقه في جوجل على طول. اللينك بتجيبه من ملف "
             "نشاطك على جوجل ← «اطلب تقييمات». ولوحة خدمة العملاء بتعرض "
             "إجابات أسئلة المؤسسة.",
             "<b>A survey that follows the answers:</b> under the survey "
             "editor → «Questions and jumps», add the organisation's own "
             "questions, order them, and on each answer say «go to question "
             "N» or «finish». A branch question appears only when an answer "
             "leads to it, and families see one question per screen. It ends "
             "on a thank-you in the organisation's name, logo and colour: an "
             "unhappy family is told someone will call. With a Google review "
             "link set in the survey editor, «Review us on Google» shows to "
             "everyone who answered, not only the happy ones — Google forbids "
             "asking only the happy ones. A family that wrote a few words gets "
             "«Copy what you wrote and review us on Google», to paste straight "
             "in. The link comes from your Google Business Profile → «Ask for "
             "reviews». The customer-service board shows the answers to the "
             "organisation's questions."),
            ("<b>الاستبيان حسب الخدمة:</b> في «الأسئلة والقفزات» كل سؤال من "
             "أسئلة المؤسسة له خانة «بيتسأل بعد»: تختار تطعيم، كشف، متابعة… "
             "والسؤال مش بيتسأل غير للي زيارته كان فيها الخدمة دي. البرنامج "
             "بيعرف الخدمة من فاتورة الزيارة (ومن التطعيم المسجّل في نفس اليوم)، "
             "والزيارة اللي لسه ما اتعملهاش فاتورة بتتحسب كشف — أو متابعة لو "
             "اتحجزت متابعة. خانة فاضية = بعد أي زيارة زي الأول. وتحت فيه "
             "«أسئلة جاهزة حسب الخدمة»: الوصول والحجز، النضافة، الانتظار، شرح "
             "التطعيم، الممرضة وقت التطعيم، شرح الدكتور، ميعاد المتابعة — "
             "«أضف» وتعدّل بعدها. وفي لوحة خدمة العملاء: فلتر «الخدمة» فوق "
             "بيقصر اللوحة كلها على خدمة واحدة، وفي تبويب الأقسام جدول «حسب "
             "الخدمة» بالأرقام وأسئلة المؤسسة لكل خدمة جنب بعض.",
             "<b>The survey by service:</b> under «Questions and jumps» each "
             "of the organisation's questions has «Asked after»: choose "
             "vaccination, check-up, follow-up… and only families whose visit "
             "had that service are asked it. The program reads the service "
             "from the visit's bill (and a vaccine recorded the same day); a "
             "visit not billed yet counts as a check-up — or a follow-up when "
             "it was booked as one. Empty means after every visit, as before. "
             "Below, «Ready-made questions by service»: getting here and "
             "booking, cleanliness, the wait, the vaccine explained, the nurse "
             "during the vaccine, the doctor's explanation, the follow-up date "
             "— press «Add», then edit. On the customer-service board, the "
             "«Service» filter narrows the whole board to one service, and "
             "the units tab has a «By service» table with the figures and the "
             "organisation's questions per service side by side."),
            ("<b>صفحة التقييم اللي برّه البرنامج:</b> صفحة صغيرة على النت "
             "(Vercel) الأهل بيقيّموا منها، والبرنامج بيفضل جوّه العيادة. "
             "اللي بيطلع اسم المؤسسة واللوجو واسم القسم والأسئلة بس — من غير "
             "اسم الطفل ولا التليفون. البرنامج بيسحب الردود كل ١٠ دقايق "
             "وبيمسحها من برّه. عنوانها ومفتاحها في clinic.env، والخطوات في "
             "outside/survey/README.md.",
             "<b>The survey page outside the program:</b> a small page on "
             "the internet (Vercel) families rate from, while the program "
             "stays inside the clinic. What leaves is the organisation's "
             "name and logo, the unit's name and the questions — no child's "
             "name or phone. The program collects answers every 10 minutes "
             "and deletes them outside. Its address and key live in "
             "clinic.env; the steps are in outside/survey/README.md."),
            ("<b>التقييم على موقع العيادة:</b> لعيادة فاتحة «إدارة موقعك»: "
             "في شاشة الاستبيان (الرسائل ← الاستبيان) اختار «صفحة التقييم على "
             "موقع العيادة»، واللينك اللي بيوصل الأهل بيبقى على موقعك نفسه "
             "(‎/rate/‎) من غير Vercel ولا Supabase — بنفس مفاتيح الموقع "
             "SITE_URL وSITE_SYNC_KEY. الأسئلة بتظهر وتستخبى من نفس الشاشة "
             "(خانة «ظاهر» جنب كل سؤال)، والردود بتتسحب للبرنامج. ولو الطريقة "
             "«لينك الصفحة المدمجة» واللينك مش هيفتح برّه العيادة، الشاشة بتقولها "
             "بالأحمر، والبرنامج ما بيبعتوش (بيتسجّل «ما اتبعتش» في سجل الرسائل). "
             "وأي تعديل في الأسئلة بيترفع على طول للاستبيانات اللي لسه محدش "
             "جاوبها.",
             "<b>The survey on the clinic's website:</b> for a clinic running "
             "«Your website»: in the survey screen (Messages → Survey) choose "
             "«The survey page on the clinic's website», and the link families "
             "get is on your own site (/rate/) — no Vercel, no Supabase, with "
             "the site's keys SITE_URL and SITE_SYNC_KEY. Questions are shown "
             "and hidden on the same screen (the «shown» box by each), and the "
             "answers come into the program. If the mode is «built-in page "
             "link» and the link would not open outside the clinic, the screen "
             "says so in red and the program does not send it (it is logged as "
             "not sent). Any change to the questions goes up at once to the "
             "surveys not answered yet."),
            ("<b>سياسة الخصوصية:</b> الـ Worker بتاع الموقع بيقدّم سياسة "
             "خصوصية العيادة على ‎/privacy‎ (عربي) و‎/privacy?lang=en‎ "
             "(إنجليزي)، باسم العيادة وعنوانها وتليفونها من آخر «انشر على "
             "الموقع». ده العنوان اللي بيتكتب في Meta في «Privacy policy URL»، "
             "و‎/privacy#delete‎ في «User data deletion»، قبل مراجعة التطبيق "
             "اللي بيشيل رسايل واتساب وماسنجر وإنستجرام.",
             "<b>Privacy policy:</b> the website's Worker serves the clinic's "
             "privacy policy at /privacy (Arabic) and /privacy?lang=en "
             "(English), with the clinic's name, address and phone from the "
             "last «Publish to the website». That address goes in Meta's "
             "«Privacy policy URL», and /privacy#delete in «User data "
             "deletion», before the review of the app that carries the "
             "clinic's WhatsApp, Messenger and Instagram messages."),
            ("<b>التقييم على صفحة الأهل:</b> لعيادة رافعة «الأهل أونلاين»: في "
             "شاشة الاستبيان (الرسائل ← الاستبيان) اختار «زرار ⭐ قيّم الزيارة على "
             "صفحة الأهل». الاستبيان بيترفع على نفس صفحة الأهل (‎/rate/‎) بمفاتيحها "
             "PARENTS_PAGE_URL وPARENTS_SYNC_KEY، وصفحة الطفل بيبقى فيها زرار "
             "«⭐ قيّم الزيارة» لكل زيارة لسه ماتقيّمتش — فالأهل مش محتاجين لينك "
             "لوحده. الردود بتتسحب للبرنامج وبتتحكم بنفس قواعد الاستبيان (والتقييم "
             "الوحش بيفتح شكوى)، والزرار بيختفي بعد ما الزيارة تتقيّم. ومحتاج صفحة "
             "الأهل تترفع بنسخة pp-4 أو أحدث (ملفات الـ IT من شاشة «الأهل أونلاين»).",
             "<b>The survey on the parents' page:</b> for a clinic running "
             "«Parents online»: in the survey screen (Messages → Survey) choose "
             "«A ⭐ Rate the visit button on the parents' page». The survey goes "
             "up on the parents' page itself (/rate/) with its keys "
             "PARENTS_PAGE_URL and PARENTS_SYNC_KEY, and the child's page shows "
             "a «⭐ Rate the visit» button for every visit not rated yet — so the "
             "family needs no link of its own. Answers come into the program and "
             "are judged by the survey's own rules (a poor score opens a "
             "complaint), and the button goes once the visit is rated. The "
             "parents' page must be uploaded at version pp-4 or later (the IT files from "
             "the «Parents online» screen)."),
            ("<b>شكل صفحة التقييم:</b> في شاشة الاستبيان (الرسائل ← الاستبيان) "
             "كارت «شكل صفحة التقييم»: ٤ قوالب (ناعم، رسمي، بسيط، مرح للأطفال)، "
             "و٤ طرق حركة (ظهور هادي، انزلاق، نطّة خفيفة، من غير حركة)، والزوايا، "
             "ولون خاص بالتقييم لو مش عايز لون العيادة. اللوجو والاسم من الإعدادات. "
             "المعاينة جنبك هي الصفحة نفسها بأسئلتك وتقدر تجاوب فيها من غير ما "
             "حاجة تتبعت، والشكل بيطلع على صفحة Vercel وعلى موقع العيادة أول ما "
             "تحفظ. واللي عامل «تقليل الحركة» على موبايله مش بيشوف حركة خالص.",
             "<b>How the survey page looks:</b> on the survey screen (Messages → "
             "Survey), the «How the survey page looks» card: 4 templates (soft, "
             "formal, plain, playful), 4 kinds of motion (gentle fade, slide, "
             "little bounce, none), the corners, and a colour of its own if not "
             "the clinic's. The logo and name come from Settings. The preview "
             "beside you is the page itself with your questions — you can answer "
             "it and nothing is sent — and the look reaches the Vercel page and "
             "the clinic's website as soon as you save. A phone set to reduce "
             "motion gets none."),
            ("<b>هب واحد</b> لكل الرسائل: قالب لكل نوع (تأكيد حجز، تذكير "
             "تطعيم، متابعة، استبيان…)، وتشغيل/إيقاف و<b>تلقائي أو يدوي</b> "
             "لكل نوع على حدة.",
             "<b>One hub</b> for every message: a template per type "
             "(confirmation, vaccination reminder, follow-up, survey…), each "
             "with on/off and <b>automatic or manual</b> sending."),
            ("<b>جدول اليوم</b>: ابعت جدول الطبيب له، أو أخطر كل مرضى اليوم.",
             "<b>Today's roster</b>: send a doctor their day, or notify all of "
             "today's patients."),
            ("<b>المناسبات</b> وأعياد الميلاد، و<b>ردود سريعة</b> جاهزة "
             "للاستقبال.",
             "<b>Occasions</b> and birthdays, plus <b>quick replies</b> for "
             "reception."),
            ("<b>صندوق وارد موحّد</b> بيربط الرسالة الواردة بالمريض تلقائياً من "
             "رقمه.",
             "<b>A unified inbox</b> that matches an incoming message to the "
             "patient by their number."),
            ("<b>استبيان الرضا</b> بيتبعت بعد الزيارة (نجوم للطبيب وللخدمة "
             "وNPS)، وتحليلاته بتظهر لكل طبيب.",
             "<b>The satisfaction survey</b> goes out after the visit (stars "
             "for the doctor and the service, plus NPS), and its analysis "
             "shows per doctor."),
            ("<b>حدود الإرسال</b>: نافذة زمنية، حد يومي، وإيقاف الرسائل لمريض "
             "بعينه — عشان البرنامج مايتحوّلش لمصدر إزعاج.",
             "<b>Sending limits</b>: a time window, a daily cap, and an opt-out "
             "per patient — so the system never becomes a nuisance."),
            ("<b>رسايل SMS</b> (قناة إضافية، مقفولة لحد ما تشغّلها): من «الاتصال "
             "بواتساب والإعدادات ← رسايل SMS» اختار شركتك من الجاهز (SMS Misr، Victory Link، "
             "CEQUENS) أو اكتب بيانات أي شركة تانية زي شرحها — العنوان، واسم المرسل، "
             "واسم المستخدم والمفتاح، وشكل الطلب، وكود اللغة — أو اختار OpenSMS لموبايل "
             "Android على شبكة العيادة، وجرّب برسالة تجربة قبل أول رسالة. علّم أنهي أنواع رسايل تروح SMS بدل واتساب، أو خليها "
             "تتبعت SMS لما الرسالة ما توصلش على واتساب — لو الإرسال فشل، أو واتساب رجع "
             "قال بعدها إن الرقم ملوش واتساب. والـSMS ظاهرة كمان في «القنوات» بحالتها "
             "(شغالة، محتاجة إعداد، مقفولة) ولينك إعداداتها. ولو الشركة بتبعت تقارير وصول، حط "
             "العنوان اللي في الشاشة عندها، والرسالة بتتعلّم «وصلت» أو «فشلت». "
             "الرسالة العربي ٧٠ حرف والجزء ٦٧. بيشتغل مع الإرسال التلقائي بس.",
             "<b>SMS messages</b> (an extra channel, off until switched on): under "
             "«WhatsApp connection & settings → SMS messages» enter your SMS company's "
             "details — pick yours from the presets (SMS Misr, Victory Link, CEQUENS) "
             "or enter any other company's as its documentation gives them: "
             "address, sender name, user name and key, request body and language "
             "code — or pick OpenSMS for an Android phone on the clinic's "
             "network, and send a test before the first message. Tick which message types go by SMS instead of "
             "WhatsApp, or have a message sent by SMS when it does not reach "
             "WhatsApp — when sending fails, or when WhatsApp reports later that "
             "the number has no WhatsApp. SMS also shows on «Channels» with its "
             "state (sending, needs setting up, off) and a link to its settings. If "
             "the company sends delivery reports, give it the address on the "
             "screen and messages are marked delivered or failed. An Arabic SMS "
             "is 70 characters, 67 per part. Automatic sending only."),
            ("<b>اختيار شركة SMS في مصر:</b> الشركات بتبيع باقات رسايل مدفوعة مقدماً، "
             "والرسالة بتتحسب بقروش (بتقل كل ما الباقة تكبر)، وكل جزء من الرسالة "
             "الطويلة بيتحسب لوحده. اسم المرسل (اسم العيادة بالإنجليزي) لازم يتسجل "
             "الأول، ومحتاج غالباً السجل التجاري وخطاب من العيادة، وبياخد من أسبوعين "
             "لتلاتة؛ والأسماء العامة زي INFO ما بتتقبلش. قبل ما تختار اسأل الشركة: "
             "عندها API؟ بتبعت تقارير وصول على عنوان؟ بتغطي الأربع شبكات؟ وخد منها "
             "شرح الـAPI علشان تملا خانات الشاشة.",
             "<b>Choosing an SMS company in Egypt:</b> companies sell prepaid "
             "message bundles; each message costs a fraction of a pound (less in "
             "larger bundles), and every part of a long message is charged. The "
             "sender name (the clinic's name in English) must be registered first, "
             "usually with the commercial registration and a letter from the "
             "clinic, and takes two to three weeks; generic names such as INFO are "
             "refused. Before choosing, ask the company: does it have an API? Does "
             "it send delivery reports to an address? Does it cover all four "
             "networks? And get its API documentation to fill in the screen."),
        ],
    },
    {
        # CONNECTHUB_PLAN.md — every channel in the one inbox, and the
        # families who asked and have not come yet.
        "key": "channels_desk",
        "module": "messages",
        "icon": "diagram-3",
        "title": ("كل القنوات في صندوق واحد والعملاء المحتملين",
                  "Every channel in one inbox, and leads"),
        "lines": [
            ("<b>الصندوق واحد لكل القنوات</b>: واتساب وماسنجر وإنستجرام وتليجرام "
             "وتيك توك وإيميل العيادة — كل محادثة عليها علامة قناتها، والرد بيطلع "
             "على القناة اللي الأهل كتبوا منها آخر مرة.",
             "<b>One inbox for every channel</b>: WhatsApp, Messenger, "
             "Instagram, Telegram, TikTok and the clinic's e-mail — each "
             "conversation shows its channel, and a reply goes out on the "
             "channel the family last wrote from."),
            ("<b>الجرس بيتحدّث لوحده</b>: أي صفحة مفتوحة في البرنامج بتسأل كل دقيقة "
             "(وهي قدامك على الشاشة)، فعدد الجرس بيتغيّر من غير ما تعمل تحديث، ولما "
             "توصل رسالة جديدة من واتساب أو ماسنجر أو إنستجرام بيطلع تحت «وصلت رسالة "
             "جديدة» بزرار «افتح الرسايل» وصوت خفيف، ولما الأهل يقيّموا بيطلع «وصل تقييم "
             "جديد» بزرار «شوف التقييمات»، وفي الجرس «تقييم جديد من الأهل» — بالأحمر لو "
             "فيهم تقييم ضعيف — لحد ما تفتح «إجابات الاستبيان». والتنبيه بيقول جت منين "
             "(واتساب، ماسنجر، إنستجرام) ومين («الأم · سارة»): رقم الواتساب بيتعرف من "
             "أرقام الأهل في الملف، وحساب ماسنجر أو إنستجرام بتقول عليه مرة واحدة وانت "
             "بتربطه بالطفل، أو من كارت «مين صاحب الحساب ده؟» في المحادثة (الأم، الأب، "
             "العم، الخالة، ولي الأمر…). وفي ملف الطفل، تحت كل أب أو أم، بتلاقي رقمه "
             "وحساباته المربوطة، وحسابات باقي العيلة تحتهم. ونفس السؤال ده بيجيب الرسايل "
             "اللي مستنية على الوسيط (Cloudflare)، فطول ما البرنامج مفتوح على أي "
             "جهاز الرسالة بتوصل في حدود دقيقة.",
             "<b>The bell updates itself</b>: any open page of the program asks "
             "once a minute (while it is on screen), so the bell's count changes "
             "without a reload, and when a new WhatsApp, Messenger or Instagram "
             "message arrives «A new message arrived» shows at the bottom with an "
             "«Open messages» button and a soft chime; when a family rates the "
             "clinic «A new rating arrived» shows with «See the ratings», and the "
             "bell says «new ratings from families» — red if one is low — until "
             "you open the survey answers. The notice says where a message came "
             "from (WhatsApp, Messenger, Instagram) and who («Mother · Sara»): a "
             "WhatsApp number is recognised from the parents' numbers on file, and "
             "a Messenger or Instagram account is said once — when linking it to "
             "the child, or from the conversation's «Whose account is this?» card "
             "(mother, father, uncle, aunt, guardian…). The child's file lists, "
             "under each parent, their number and linked accounts, and the rest "
             "of the family's below. The same look collects "
             "what waits on the relay (Cloudflare), so while the program is open "
             "on any computer a message arrives within about a minute."),
            ("<b>توزيع المحادثات</b> (الصندوق ← «إعدادات التوزيع»): يدوي، أو البرنامج "
             "يقترح مين ياخد المحادثة وحد يوافق بدوسة، أو يوزّع لوحده — بقواعد "
             "بتعدّلها: مين بياخد محادثات، ولموضوع معيّن (شكوى، نتيجة، سعر…) أو "
             "لقناة معيّنة مين، والأقل شغل أو بالدور، والمحادثة تفضل مع اللي "
             "ماسكها. كل واحد يقدر يدوس «أنا مش متاح دلوقتي». ولو محدش رد بعد "
             "الدقايق اللي تحددها بيظهر تنبيه على الجرس للي ماسكها، وبعد وقت "
             "أطول للمشرفين — ولو اخترت، بتتنقل لحد تاني ويتكتب في السجل.",
             "<b>Conversation routing</b> (the inbox → «Routing settings»): by "
             "hand, or the program suggests who should take a conversation and a "
             "person accepts with one press, or it hands them out itself — by "
             "rules you edit: who takes conversations, who takes a topic "
             "(complaint, result, price…) or a channel, least busy or taking "
             "turns, and a conversation stays with whoever holds it. Anyone can "
             "press «I'm away now». If nobody replies within the minutes you set, "
             "the holder sees it on the bell, and after a longer time the "
             "supervisors do — and, if you chose so, it moves to someone else and "
             "the log says so."),
            ("<b>الشخص بيتعرف من رقمه أو حسابه، عمره ما بيتعرف من اسمه.</b> "
             "المحادثة اللي مش مربوطة بملف بتفضل لوحدها لحد ما تربطها بنفسك "
             "بـ«اربط بملف» — وبعدها كل رسايلها بتنقل على ملف الطفل، والجديد "
             "بيوصل هناك لوحده.",
             "<b>A person is known by their number or account, never by "
             "their name.</b> A conversation not on a file stays apart until "
             "you link it yourself — then all its messages move to the "
             "child's file, and new ones arrive there by themselves."),
            ("<b>قبل ما تكتب الشاشة بتقولك المسموح</b>: ماسنجر وإنستجرام ٢٤ ساعة "
             "من آخر رسالة منهم (وبعدها بس رد موظف لحد ٧ أيام لو العيادة واخدة "
             "موافقة Meta)، تيك توك ١٠ ردود في ٤٨ ساعة، إنستجرام لحد ١٠٠٠ بايت. "
             "و<b>التعليق على بوست</b> ليه رد خاص واحد بس في خلال ٧ أيام — "
             "ومفيش أي كلام طبي في التعليقات العامة.",
             "<b>Before you type, the screen says what is allowed</b>: "
             "Messenger and Instagram 24 hours after their last message (then "
             "only a person's reply for up to 7 days, if the clinic is "
             "approved by Meta), TikTok 10 replies in 48 hours, Instagram up "
             "to 1000 bytes. A <b>comment on a post</b> gets one private "
             "reply within 7 days — and nothing medical in public comments."),
            ("<b>العملاء المحتملين</b> (خدمة العملاء ← «العملاء المحتملين»): كل "
             "حد سأل ولسه ما حجزش، من أي قناة — حتى المكالمة والحضور والتعليق "
             "اللي شفته بإيدك. سجّله بالمصدر والحملة، وحط مسؤول وميعاد "
             "متابعة؛ المتابعة اللي ميعادها فات بتطلع فوق. والتعليق والإعلان "
             "بيعملوه لوحدهم.",
             "<b>Leads</b> (Customer service → «Leads»): everyone who asked "
             "and has not booked, from any channel — even a call, a walk-in "
             "or a comment you saw yourself. Log the source and campaign, "
             "give it an owner and a follow-up date; overdue follow-ups come "
             "first. Comments and ads create them by themselves."),
            ("<b>«حوّله لطلب موعد»</b> بيوديه لنفس طابور الطلبات ونفس موافقة "
             "الدكتور — ومحتاج رقم تليفون. «غير مكتمل» محتاج سبب. وتحت اللوحة: "
             "جم منين، كام اتحوّل، وكام اتحجز فعلاً، لكل قناة ولكل حملة.",
             "<b>«Make a booking request»</b> sends it to the same request "
             "queue and the same doctor approval — and needs a phone number. "
             "«Not completed» needs a reason. Under the board: where they "
             "came from, how many became a request and how many actually "
             "booked, per channel and per campaign."),
            ("<b>الصور والملفات</b> اللي الأهل بيبعتوها على أي قناة بتتحفظ — "
             "مش لينك — ولو الشخص مربوط بملف بتنزل في ملف الطفل ومكتوب عليها "
             "جت منين. و<b>رد خارج المواعيد</b> بيتبعت على نفس القناة مرة كل "
             "١٢ ساعة.",
             "<b>Photos and files</b> families send on any channel are kept — "
             "not a link — and, when the person is on a file, land in the "
             "child's file marked with where they came from. The <b>out-of-"
             "hours reply</b> goes on the same channel once every 12 hours."),
        ],
    },
    {
        "key": "channels_setup",
        "module": "messages",
        "capability": "messages_setup",
        "icon": "plug",
        "title": ("ربط القنوات وصفحة «اطلب موعد»", "Connecting channels, and the request page"),
        "lines": [
            ("<b>واتساب الرسمي من غير عنوان عام للعيادة</b> (وسيط Cloudflare): Meta مابتقدرش توصل للبرنامج "
             "جوه العيادة، فبتبعت لوسيط على Cloudflare بيشيل كل رسالة زي ما جت، والبرنامج بيلمّها كل دقيقة "
             "وهو شغال: ردود الأهل والرسايل الجديدة بتدخل المحادثات، و«اتبعت / وصلت / اتقرت» بتتحدّث على "
             "رسايل العيادة. لو البرنامج مقفول، الرسايل بتستنى هناك لحد ٧ أيام وبتدخل أول ما يفتح. البرنامج "
             "هو اللي بيتأكد من توقيع Meta بالـ App Secret اللي في إعداداته، والوسيط ما بيشوفش مفتاح الواتساب "
             "ولا الـ App Secret. عنوان الوسيط ومفتاحه في <code>clinic.env</code> "
             "(<code>WA_RELAY_URL</code> و<code>WA_RELAY_KEY</code>)، وأول ما يتكتبوا عنوان Meta في «الربط» "
             "بيبقى عنوان الوسيط، و«اختبر» بيبعت للوسيط كلمة التحقق لوحده. "
             "<b>الماسنجر وإنستجرام بنفس الوسيط</b>: في «القنوات» رابط الاستقبال بتاع ماسنجر وإنستجرام بيبقى "
             "عنوان الوسيط نفسه، وكلمة التحقق بتاعتهم بتتبعت للوسيط مع كلمة الواتساب، فاكتبهم في إعدادات "
             "الـ Webhook بتاعة الصفحة وإنستجرام في Meta. البرنامج بيتأكد من التوقيع بالـ App Secret بتاع "
             "الصفحة (أو بتاع الواتساب لو تطبيق Meta واحد للتلاتة)، والقناة اللي مش مفتوحة في «القنوات» "
             "رسايلها بتتشال من الوسيط من غير ما تتسجل. "
             "<b>الرسايل الأوتوماتيك</b> (التذكير، الاستبيان بعد الزيارة، أعياد الميلاد…): Meta مابتوصّلش "
             "رسالة عادية لحد ما كتبش للعيادة آخر ٢٤ ساعة، فكل نوع بيتربط بقالبه المعتمد في «الرسايل "
             "الأوتوماتيك على القوالب المعتمدة» (سطر لكل نوع: النوع | اسم القالب | المتغيرات بالترتيب) "
             "وبيطلع بيه في أي وقت. نصوص القوالب الجاهزة للتقديم لـ Meta في <code>docs/WHATSAPP_TEMPLATES.md</code>. "
             "السطر الغلط بيظهر بالأحمر وسببه، والنوع اللي مش مربوط بيطلع رسالة عادية زي الأول. "
             "<b>قوالب Meta من البرنامج</b>: في «الربط» ← «قوالب Meta للرسايل الأوتوماتيك» البرنامج بيجهّز "
             "قالب لكل رسالة أوتوماتيك من كلام العيادة نفسه ({patient} بتبقى {{1}}…)، وإنت تدوس «ابعت لـ Meta» "
             "لكل واحدة؛ مفيش حاجة بتروح لـ Meta لوحدها. وطول ما فيه قالب مستني، البرنامج بيسأل Meta لوحده كل نص ساعة، "
             "ولما توافق أو ترفض بيظهرلك في الجرس «Meta وافقت / رفضت…» لحد ما تفتح الكارت. وتقدر برضه تدوس «حدّث الحالة»: "
             "اللي اتوافق عليه بيتضاف للقوالب المعتمدة ويتربط بنوعه لوحده، واللي اترفض بيظهر سببه وتقدر تبعته "
             "تاني بعد ما تعدّل كلامه. Meta مابتقبلش رسالة بتبدأ أو بتخلص باسم أو تاريخ، فالبرنامج بيحط «أهلاً،» "
             "في أولها أو اسم العيادة في آخرها في النسخة اللي رايحة لـ Meta بس، والشاشة بتقول إيه اللي اتعمل. "
             "وقالب عيد الميلاد (وأي نوع ليه صورة) بيروح بصورته فوق، والباقي بلوجو العيادة. "
             "<b>الاستبيان السريع بالزراير</b>: في «الاستبيان» علّم «ابعت الاستبيان السريع»، وابعت قالبه لـ Meta؛ "
             "بعد الزيارة الأهل بيوصلهم «إزاي كانت الزيارة؟» بتلات زراير (ممتاز / كويس / مش كويس)، وبعدها سؤال "
             "قصير بزراير، وشكر فيه لينك جوجل لللي قال «ممتاز» والاستبيان الكامل لللي أول مرة ييجوا (أو للكل أو لمحدش، "
             "إنت تختار). «مش كويس» بتروح صندوق الرسايل كشكوى. وفي «القنوات» كل قناة في كارت فيه حالتها "
             "وخطوتها الجاية، وإعدادات ربط الحسابات متطبّقة تحت ـ «اربطها» بتفتح بتاعة القناة على طول. "
             "<b>رقم العيادة على الموبايل وعلى البرنامج مع بعض</b>: الرقم بيفضل على تطبيق WhatsApp Business "
             "على موبايل العيادة. دوس «اربط الواتساب» في «الربط»: بيفتح شباك Meta فيه كود QR، امسحه بموبايل العيادة "
             "ووافق من WhatsApp Business، والبرنامج بيكمّل لوحده: بياخد مفتاح العيادة "
             "من Meta ورقم الحساب ورقم الخط، ويشغّل استقبال الواتساب، ويربط التطبيق بالحساب، ويطلب جهات الاتصال "
             "والمحادثات القديمة، ويقولك «تم الربط». محتاج قبلها App ID وConfiguration ID والـ App Secret (مرة "
             "واحدة، ولو مكتوب في إعدادات فيسبوك بيتاخد من هناك). اللي الاستقبال بيبعته من الموبايل بيظهر في محادثات البرنامج كرسالة من العيادة. "
             "«اسحب جهات الاتصال» و«اسحب المحادثات القديمة» (آخر ١٨٠ يوم) — كل واحدة مرة واحدة بس في خلال "
             "٢٤ ساعة من الربط؛ المحادثات القديمة بتدخل من غير رد تلقائي ومن غير ما تتكرر، وجهات الاتصال "
             "مابتتعملش مرضى. افتح التطبيق على الموبايل كل فترة: لو اتقفل حوالي ١٤ يوم Meta بتفصل الربط. "
             "<b>تكلفة واتساب</b> (زرار «تكلفة واتساب» فوق في خدمة عملاء المرضى): Meta بتحاسب بالدولار على كل قالب "
             "بيتبعت عن طريق Cloud API. «التسويق» (عيد الميلاد والاسترجاع) أغلى من «الخدمة» (التذكير والاستبيان)، "
             "والرد في خلال ٢٤ ساعة من آخر رسالة الأهل بعتوها مجاني، وكمان قالب الخدمة لو اتبعت والـ ٢٤ ساعة مفتوحة. "
             "البرنامج بيسجّل نوع كل رسالة وقت ما بتطلع، ويحسب: عدد الرسايل × سعرها بالدولار × سعر الدولار × (١ + رسوم البنك). "
             "الأسعار وسعر الدولار إنت اللي بتكتبهم من صفحة أسعار Meta لمصر (Meta بتغيّرها)، ورسوم البنك ١٥٪ لو ما غيّرتهاش. "
             "الشاشة بتوري تكلفة الشهر، والمجاني والمدفوع، والمتوقع من الرسايل اللي في الطابور، والنوع اللي واخد أكبر جزء من "
             "الفاتورة، وزرار «هات رقم Meta» بيجيب الفاتورة الحقيقية من حساب Meta تقارنها بحساب البرنامج. "
             "اكتب «ميزانية الشهر» بالجنيه: لما التكلفة توصل ٨٠٪ الجرس بيحذّر المدير والأطباء (أو المدير بس)، ولما تعدّيها "
             "التحذير بيبقى أحمر، ولو علّمت «وقّف رسايل المناسبات» عيد الميلاد والاسترجاع بيطلعوا لينك تبعته بإيدك لحد الشهر الجاي، "
             "والتذكيرات والاستبيان بيكمّلوا. عشان توفّر: رد على الأهل جوه الـ ٢٤ ساعة، وخلّي النوع اللي مش بيجيب نتيجة يدوي "
             "(اللينك اليدوي ببلاش)، وحط حد للرسايل في اليوم.",
             "<b>Official WhatsApp without a public address</b> (the Cloudflare relay): Meta cannot reach the "
             "program inside the clinic, so it delivers to a relay on Cloudflare that keeps each message as it "
             "came, and the program collects them every minute while it runs: families' replies and new "
             "messages land in the conversations, and «sent / delivered / read» updates on the clinic's "
             "messages. With the program off they wait there up to 7 days and arrive as soon as it opens. The "
             "program checks Meta's signature with the App Secret in its own settings; the relay never sees "
             "the WhatsApp key or the App Secret. The relay's address and key are in <code>clinic.env</code> "
             "(<code>WA_RELAY_URL</code> and <code>WA_RELAY_KEY</code>); once they are, the Meta address under "
             "«Connecting» is the relay's, and «Test» hands the relay the verify token by itself. "
             "<b>Messenger and Instagram through the same relay</b>: under «Channels» their callback URL is the "
             "relay's address, and their verify token is handed to the relay with WhatsApp's, so enter them in "
             "the Page's and Instagram's webhook settings in Meta. The program checks the signature with the "
             "Page app's App Secret (or WhatsApp's, when one Meta app serves all three), and a channel not "
             "switched on under «Channels» is cleared from the relay without being filed. "
             "<b>Automatic messages</b> (reminders, the survey after a visit, birthdays…): Meta does not deliver "
             "a plain message to anybody who has not written to the clinic in the last 24 hours, so each type "
             "is tied to its approved template under «Automatic messages on approved templates» (one line per "
             "type: type | template name | the variables in order) and leaves as it at any time. The template "
             "texts ready to submit to Meta are in <code>docs/WHATSAPP_TEMPLATES.md</code>. A wrong line shows in "
             "red with its reason, and a type not tied leaves as a plain message, as before. "
             "<b>Meta templates from the program</b>: under «Connection» → «Meta templates for the automatic "
             "messages» the program drafts one template per automatic message from the clinic's own wording "
             "({patient} becomes {{1}}…), and you press «Send to Meta» for each; nothing goes to Meta by "
             "itself. While any template waits, the program asks Meta by itself every half hour, and an "
             "approval or a rejection shows in the bell until you open the card. You can also press «Refresh»: an approved one is added to "
             "the approved templates and tied to its type by itself, and a rejected one shows why and can be "
             "sent again after its wording is changed. A birthday template (and any type with a picture) goes with "
             "its picture on top, the rest with the clinic's logo. <b>Quick survey with buttons</b>: tick it under "
             "«Survey» and send its template to Meta; after the visit the family gets «How was the visit?» with "
             "three buttons, one short question with buttons, then thanks with the Google page for «Excellent» "
             "and the full survey for first-time families (or everyone, or no one). «Not good» lands in the "
             "inbox as a complaint. Meta refuses a message that starts on a name or a date, "
             "so it shows in red until it starts with a word; one that ends on a link gets the clinic's name "
             "added at its end. Under «Channels» each channel is a card with its status and its next step, and "
             "the accounts' settings are folded below — «Connect» opens that channel's straight away. "
             "<b>The clinic's number on the phone and in the program at once</b>: the number stays on the "
             "WhatsApp Business app on the clinic's phone. Press «Link WhatsApp» under «Connection»: a window with a "
             "QR code opens; scan it with the clinic's phone and approve in WhatsApp Business, and "
             "the program finishes on its own — it takes the clinic's key from Meta with the account and line "
             "numbers, turns WhatsApp receiving on, ties the app to the account, asks for the contacts and the "
             "old chats, and says «Linked». It needs the App ID, the Configuration ID and the App Secret first "
             "(once; the one written in the Facebook settings is used if this one is empty). "
             "What reception sends from the phone shows in the program's conversations as the clinic's own "
             "message. «Bring in the contacts» and «Bring in the old chats» (the last 180 days) work once each, "
             "within 24 hours of linking; old chats arrive with no automatic reply and never twice, and "
             "contacts are not made patients. Open the app on the phone now and then: after about 14 days "
             "closed, Meta disconnects it. "
             "<b>WhatsApp costs</b> (the «WhatsApp costs» button at the top of Patient Customer Service): Meta "
             "bills in dollars for each template sent through the Cloud API. «Marketing» (birthdays and recalls) "
             "costs more than «utility» (reminders and the survey); a reply within 24 hours of the family's last "
             "message is free, and so is a utility template sent while those 24 hours are open. The program records "
             "each message's kind as it leaves and works out: messages × their dollar price × the dollar rate × "
             "(1 + the bank's fee). You enter the prices and the rate from Meta's price page for Egypt (Meta changes "
             "them); the bank fee is 15% unless you change it. The screen shows the month's cost, free and paid "
             "messages, what the queued ones are expected to cost, the type taking the biggest part of the bill, "
             "and «Get Meta's figure» fetches the real bill from the Meta account to compare. Enter a «monthly "
             "budget» in pounds: at 80% the bell warns the admin and the doctors (or the admin only), past it the "
             "warning turns red, and with «hold occasion messages» ticked, birthdays and recalls come out as a link "
             "to send by hand until next month while reminders and the survey carry on. To save: answer families "
             "within the 24 hours, set a type that brings nothing to manual (the manual link is free), and keep a "
             "daily cap."),
            ("<b>الأهل أونلاين</b> (الإعدادات ← كل الإعدادات في أبوابها ← التقنية ← «الأهل أونلاين»، للمدير): "
             "صفحة الطفل بتتحط برّه العيادة على Cloudflare متشفّرة، والأهل بيفتحوها بتاريخ ميلاد الطفل وآخر ٤ أرقام "
             "من الموبايل، ومفيش حاجة من برّه بتدخل البرنامج. «جهّز ملفات Cloudflare» بينزّل الملفات والشرح للـ IT، "
             "والعنوان والمفتاح بيتكتبوا في <code>clinic.env</code> بس (الشاشة بتقول اتكتبوا ولا لأ، ومابتعرضش المفتاح). "
             "«جرّب الاتصال» بيرفع صفحة طفل وهمي ويفتحها ويدّيك لينكها تجرّبه من الموبايل، و«حدّث صفحة العيادة» "
             "بيبعت الاسم واللوجو والمواعيد والإعلان. مدة الصفحة من ٧ لـ ٧٣٠ يوم (افتراضي ٩٠).",
             "<b>Parents online</b> (Settings → All settings by door → IT → «Parents online», for the admin): the "
             "child's page goes outside the clinic on Cloudflare, encrypted, and parents open it with the child's "
             "date of birth and the last 4 digits of the mobile; nothing from outside reaches the program. «Prepare "
             "the Cloudflare files» downloads the files and the guide for IT; the address and the key go in "
             "<code>clinic.env</code> only (the screen says whether they are written and never shows the key). "
             "«Test the connection» uploads a made-up child's page, opens it back and gives you its link to try on a "
             "phone; «Update the clinic's page» sends the name, logo, hours and notice. A page stays 7 to 730 days "
             "(90 by default)."),
            ("<b>صفحة الأهل للطفل</b> (تطعيمات الطفل ← «صفحة الأهل أونلاين»): «اعمل صفحة الأهل» بيرفع صفحة متشفّرة فيها "
             "التطعيمات اللي اتاخدت (بالاسم التجاري المتسجّل) والباقي من اللي بدأ في العيادة والجرعة الجاية وآخر وزن والميعاد الجاي، "
             "وبتتفتح بتاريخ الميلاد وآخر ٤ أرقام من أي رقم متسجّل للعيلة. بيظهر الكود واللينك ورسالة واتساب من غير السر، و«اقفل الصفحة» بيشيلها. "
             "لو الطفل عنده صفحة، كود شهادة التطعيم بيفتحها بعد ما تتحدّث. مفيش حاجة بتطلع لوحدها من غير ما حد يدوس. "
             "<b>منحنيات النمو (٢٢ ديسمبر):</b> لو العيادة شغالة بموديول النمو، الصفحة فيها منحنى الوزن والطول ومحيط الرأس "
             "(محيط الرأس بس لو له قراءات)، بنفس المرجع والعمر المصحّح ونفس النقط اللي في شاشة النمو، ووزن الولادة نقطة فاضية "
             "عند الصفر. الأهل يقدروا يطبعوها أو يحفظوها PDF من الصفحة. علشان تظهر، الـ IT يحدّث الـ Worker لنسخة pp-5 أو أحدث "
             "(الإعداد بيقول «قديم» لحد ما يتحدّث). "
             "<b>قياسات من البيت (٢٢ ديسمبر):</b> لو اتفتحت من إعدادات صفحة الأهل ← «قياسات من البيت» (الوزن بس افتراضياً، "
             "ويتزوّد الطول ومحيط الرأس)، الأهل يكتبوا القياس ويومه من الصفحة، ويوصل شاشة «قراءات من الأهل» (النمو، وزرار في "
             "قايمة المرضى بعدد المستني، وسطر في منحنى الطفل). مابيدخلش الملف ولا المنحنى غير لما ممرضة أو دكتور يدوس «اعتمد»، "
             "وساعتها بيبقى قياس متعلّم «في البيت» ومربع على المنحنى. لحد ما يتأكد، صفحة الأهل بس بتوريه على المنحنى معيّن برتقالي «مؤقت» "
             "بعيد عن خط الطفل (منحنى البرنامج مابيوريهوش). «ارفض» بيحفظ السبب وبيشيله من صفحتهم. جنب كل قياس آخر قياس في العيادة، "
             "والعلامة الحمرا بس لرقم برّه حدود منظمة الصحة العالمية للمستحيل لسنه. محتاج Worker نسخة pp-6. "
             "<b>نتايج الطلبات من صفحة الأهل (٢٢ ديسمبر):</b> لو اتفتحت من إعدادات صفحة الأهل ← «نتايج الطلبات من صفحة الأهل»، "
             "التحاليل والأشعة اللي الدكتور طلبها «تتعمل برّه» بتظهر للأهل في «📎 مطلوب للطفل» (الاسم، والدكتور، واليوم، والمكان)، "
             "وجنب كل واحدة «ارفع النتيجة»: صورة أو PDF، لحد ٨ ملفات. الصورة بتتصغّر والملف بيتشفّر على الموبايل، "
             "والبرنامج بياخده ويحطه على الطلب نفسه، فيظهر في «النتايج اللي وصلت» عند الدكتور اللي طلبه ومكتوب جنبه «صفحة الأهل». "
             "الملف مابيكتبش نتيجة: الدكتور بيقراه (والمساعد يقدر يقرا الأرقام أو التقرير كاقتراح) ويكتب ويحفظ. "
             "والصفحة بتقول للأهل «اترفعت» ثم «مستنية الدكتور» ثم «الدكتور شافها». محتاج Worker نسخة pp-7. "
             "<b>احفظ على الموبايل والبصمة (٢٣ ديسمبر):</b> في صفحة الطفل أو العيلة زرار «📲 احفظ على الموبايل»: أندرويد بيطلّع "
             "شباك التثبيت، والآيفون بيوري ٣ خطوات من زرار المشاركة، وجوه واتساب بيقولهم يفتحوها في المتصفح الأول. الأيقونة لوجو "
             "العيادة على مربع أبيض، والاسم اللي تحتها من إعدادات صفحة الأهل ← «📲 الأيقونة على الموبايل» (فيها معاينة على موبايل "
             "فاتح وغامق، و«اعرض الأرقام»: كام موبايل حافظ الصفحة، وكام مرة اتفتحت من الأيقونة، وكام مرة اتفعّلت البصمة، من غير "
             "أي اسم). بعد ما الأهل يفتحوا بتاريخ الميلاد، الصفحة بتسألهم «تفتحها المرة الجاية بالبصمة أو الوش؟» — والبصمة "
             "مابتطلعش من الموبايل ولا بتوصل العيادة، وبتاخد مكان «افتكرني»، و«انسى الموبايل ده» بيمسح الاتنين. لو الموبايل "
             "مايدعمهاش السؤال مابيظهرش. ومش للصفحات اللي بتتفتح بكود. محتاج Worker نسخة pp-8. "
             "<b>أيقونة الموبايل ولون الصفحة (٢٧ ديسمبر):</b> في نفس الكارت «📲 الأيقونة على الموبايل» خانة «أيقونة الموبايل»: "
             "ترفع صورة مربعة جاهزة (PNG أو JPG أو WEBP، ١٩٢ بكسل على الأقل) بدل الأيقونة اللي البرنامج بيعملها من اللوجو، لأن "
             "اللوجو العريض بيصغر في المربع ومابيتقريش. لو مش مربعة بياخد النص، والأماكن الشفافة بتبقى بيضا. و«رجّع الأيقونة من "
             "اللوجو» بيرجّعها زي ما كانت. ونفس الأيقونة تتحط على اختصار البرنامج على سطح المكتب من tools.bat ← ١٢ "
             "(بيعمل data\\pediapro.ico ويغيّر صورة «PediaPro» على سطح المكتب من غير ما يغيّر عنوانه). ولون صفحة الأهل بقى لون «شكل الموقع» الأول، ولو مش متحدد يبقى «لون العيادة»، علشان "
             "الأهل مايحسوش إنهم في موقع تاني. الاتنين بيوصلوا مع «حدّث صفحة العيادة». "
             "<b>آخر قياس والتنبيه والمواسم (٢٨ ديسمبر):</b> فوق في صفحة الطفل كارت «📏 آخر قياس»: الوزن والطول ومحيط الراس "
             "من آخر زيارة، كل واحد على شريط من «أقل» لـ«أكتر» والأخضر في النص هو المعدّل الطبيعي للسن (نفس حساب الروشتة: "
             "المئين والـ Z من البرنامج زي ما هم)؛ جوّه الأخضر مكتوب «في المعدّل الطبيعي للسن» وبرّاه «الدكتور بيتابعه معاكم». "
             "ومن إعدادات صفحة الأهل ← «تنبيه فوق صفحة الطفل» تختار تعرض الحساسية المكتوبة في الملف (زي «حساسية اللبن») "
             "و/أو المشاكل المفتوحة في قائمة المشاكل، في صندوق أحمر أول الصفحة — الاتنين مقفولين لحد ما العيادة تعلّم عليهم، "
             "ولما الدكتور يقفل المشكلة أو يمسح الحساسية بتختفي مع أول تحديث للصفحة. والصفحة بقت بألوان العيادة ولوجوها في كل جزء، "
             "وبتدخل بحركة (اللوجو يظهر وبعده الاسم والكارت)، والمواسم اللي في شاشة «الموقع» ← «المواسم» (رمضان والعيدين "
             "والكريسماس ورأس السنة وغيرهم) بتظهر فوق صفحة الأهل في نفس مواعيدها وبنفس الحركة، ولما تحفظ المواسم بتتبعت لصفحة الأهل لوحدها. "
             "محتاج Worker نسخة pp-20. "
             "<b>متابعة القلب في صفحة الأهل (٢٣ ديسمبر):</b> من «جدول متابعة القلب» ← «اللي الأهل بيشوفوه» (أو إعدادات صفحة الأهل)، "
             "دكتور شغال على لوح القلب يفتح قسم «❤️ متابعة القلب» في صفحة كل طفل عنده فتحة: ميعاد مراجعة القلب لو الدكتور حدده "
             "بنفسه أو وافق على الاقتراح (الاقتراح لوحده مابيظهرش)، والفحوص اللي القاعدة طالباها. وعلامات الخطر: البرنامج جايب "
             "مسودة من صفحات CDC وجنب كل سطر مصدره، والدكتور يزوّد ويشيل ويحفظ مسودة، وبعدين يعلّم إنه راجعها ويعتمدها. ماحدش "
             "من الأهل بيشوف سطر قبل ما يتعتمد، والصفحة بتكتب مين اعتمدها وإمتى. والنسخ القديمة بتفضل محفوظة. "
             "كروت الأهل في ملف لوحدها (parents_cards.json)، بعيد عن كروت الدكتور. "
             "<b>«طلب ميعاد» من صفحة الأهل (٢٣ ديسمبر):</b> من إعدادات صفحة الأهل ← «اطلب من العيادة» علّم «طلب ميعاد». "
             "الأهل يدوسوا الزرار، والطلب بيدخل «طلبات المواعيد» ومكتوب جنبه «صفحة الأهل»، زي أي طلب: مابياخدش ميعاد من حد، "
             "والاستقبال (أو الدكتور لو موافقته شغالة) هو اللي يحجز. ولو الطفل عنده ميعاد مراجعة قلب حدده الدكتور، الطلب بيطلب "
             "اليوم ده. وصفحة الأهل بتكتب «اتحجز ✅» باليوم والساعة، أو «كلّموا العيادة» لو الطلب اترفض أو الميعاد اتلغى (والسبب "
             "بيفضل جوه العيادة). محتاج Worker نسخة pp-9. "
             "<b>الدفع أونلاين للطلبات: إنستاباي ومحفظة (٢٦ ديسمبر):</b> من إعدادات صفحة الأهل ← «طلبات الأهل» ← «الدفع أونلاين»: "
             "علّم عليه واكتب عنوان إنستاباي و/أو رقم المحفظة والاسم اللي هيظهر للأهل (مقفول لحد ما تفتحه، ومحتاج الحسابات). "
             "بعدها أي طلب مدفوع (شهادة، تقرير) يظهر للأهل جنبه «💳 ادفع أونلاين»: المبلغ، والعنوان أو الرقم بزرار نسخ، "
             "وكود الطلب (زي R12) يكتبوه في ملاحظة التحويل، ويختاروا الطريقة ويكتبوا رقم العملية. الطلب بيوصل «طلبات الأهل» "
             "وتحته سطر أصفر «دفع أونلاين مستني تأكيد» بالطريقة ورقم العملية والمبلغ والكود. اللي بياخد فلوس يبص في تطبيق "
             "إنستاباي أو المحفظة: لو الفلوس وصلت يدوس «وصل»، فالبرنامج يعمل فاتورة الطلب ويسجّل عليها الدفعة بالطريقة ورقم "
             "العملية، والطلب اللي «قبل الاستلام» يبقى ينفع يتصدر، والصفحة تكتب «اتدفع ✅». ولو ماوصلتش يدوس «ماوصلش»، "
             "والصفحة تقول للأهل إن التحويل ماوصلش وتطلب منهم يدفعوا تاني. البرنامج عمره ما بيأكد دفع لوحده، وكله في سجل النشاط. "
             "<b>عربون الحجز (٢٧ ديسمبر):</b> في نفس الإعدادات، سطر «طلب ميعاد»: اختار «بعربون أونلاين» وخدمة الكشف، "
             "واكتب مبلغ العربون (فاضي يعني سعر الكشف كله). العربون بيدخل «حساب المريض» مش فاتورة، علشان الكشف لما يتعمل "
             "تعلّم «اخصم من رصيد العيلة» في التحصيل ويتخصم. من صفحة الأهل: طلب الميعاد عليه «ادفع أونلاين» زي الطلبات، "
             "و«دفعت» بيوصل «طلبات الأهل» و«وصل» بيدخله الحساب. ولأي حجز تاني (واتساب أو تليفون أو الموقع): في «طلبات المواعيد» "
             "جنب الطلب زرار «عربون» فيه «ابعت بيانات الدفع واتساب» برسالة جاهزة بالمبلغ والعنوان والكود (زي B15)، و«سجّل العربون» "
             "لصاحب الخزنة بعد ما يشوف الفلوس وصلت. الطلب بيبان عليه «عربون اتدفع»، ولو اترفض أو الميعاد اتلغى بيظهر «العربون في "
             "حساب المريض — رجّعه» بلينك للحساب. "
             "<b>بيانات الدفع على صفحة الحجز في الموقع (٢٧ ديسمبر):</b> لو «موقع العيادة» شغال، بعد «انشر على الموقع» "
             "فورم الحجز في الموقع بيعرض تحت «طلبك وصل» على طول مبلغ العربون وإنستاباي أو المحفظة بزرار «انسخ» والاسم، "
             "ويقول للأهل يكتبوا رقم التليفون اللي حجزوا بيه في ملاحظة التحويل (الموقع مابيعرفش كود الحجز لسه). "
             "وفي «طلبات المواعيد» طلب الموقع بيقولك تدوّر بالتليفون في تطبيق البنك. ده بيظهر بس لما «بعربون أونلاين» "
             "متختار والدفع أونلاين شغال. الـ Worker بتاع الموقع بقى بيقدّم site.js بنفسه: صفحات الموقع بتحمّله مرة واحدة من عنوان الـ Worker (<code>&lt;script src=\"https://&lt;عنوان الـ Worker&gt;/site.js\" defer&gt;</code>)، وبعد كده أي تحديث بييجي مع رفع الـ Worker من غير ما حد يلمس الموقع. "
             "محتاج Worker نسخة pp-17. "
             "<b>تقرير جهاز السكر (٢٤ ديسمبر):</b> دكتور الغدد يعلّم «اطلب تقرير جهاز السكر من الأهل» في كارت «متابعة السكر». "
             "في صفحة الطفل اللي عليه الكارت بيظهر سطر «🩸 تقرير جهاز السكر»، والأهل بيرفعوا تقرير آخر ١٤ يوم من تطبيق الجهاز (PDF أو صورة). "
             "من لوح «الغدد الصماء والسكر» في الزيارة، زرار «تقرير جهاز السكر» بيفتح التقرير جنب خاناته. «خلّي المساعد يقرا الأرقام» بينقل المطبوع بس، "
             "وبعد ما تراجعه تدوس «حط في اللوح»، فـ«الوقت جوه المدى» بيتكتب في «القراءات داخل المدى». محتاج «رفع النتايج من الأهل» شغال، وWorker نسخة pp-12. "
             "<b>قراءات السكر المكتوبة (٢٤ ديسمبر):</b> في نفس كارت «متابعة السكر»، دكتور الغدد يعلّم «اطلب قراءات السكر المكتوبة من الأهل». "
             "صفحة الطفل بيظهر فيها خمس خانات بالوقت (صايم / قبل الغدا / قبل العشا / قبل النوم / بالليل) بالـ mg/dL، والأهل يكتبوا قراية الجهاز زي ما ظهرت. "
             "القراية بتوصل «قياسات من الأهل» وحد من العيادة يأكدها أو يرفضها، وبعدها بتظهر في كارت «من البيت من آخر زيارة» في الزيارة: لكل وقت كام قراية، "
             "وآخر واحدة، وأقل وأعلى رقم. مابتتكتبش في اللوح، والبرنامج مابيحسبش منها متوسط ولا «وقت جوه المدى». محتاج Worker نسخة pp-13. "
             "<b>يوميات النوبات (٢٤ ديسمبر):</b> دكتور الأعصاب يفتح كارت «متابعة النوبات» من لوح الأعصاب (زرار «اللي الأهل بيشوفوه»). "
             "صفحة كل طفل مكتوب له «الصرع» أو «التشنج الحراري المتكرر» في قايمة المشاكل بيظهر فيها قسم بالحالة وتاريخ آخر نوبة زي ما العيادة كتبته، "
             "وعلامات «اطلبوا الإسعاف» (من صفحة CDC للإسعافات الأولية) بتظهر بس بعد ما الدكتور يعتمدها. ولو علّم «اطلب يوميات النوبات من الأهل»، "
             "الأهل يسجّلوا يوم النوبة، وعددها، وأطول واحدة بالدقايق، ولو اتدّى دوا الإنقاذ. بتوصل «قياسات من الأهل» للتأكيد، وبعدها بتظهر يوم يوم "
             "في كارت «من البيت» في الزيارة. مابتتكتبش في اللوح ومفيش حساب منها. محتاج Worker نسخة pp-14. "
             "<b>قبل التشغيل (٢٤ ديسمبر):</b> أول كارت في الإعدادات ← «🌐 الأهل أونلاين» بيقول العيادة لسه ناقصها إيه قبل ما الأهل ياخدوا اللينك، "
             "بالترتيب: العنوان والمفتاح في clinic.env، و«جرّب الاتصال» نجح على آخر نسخة من الـ Worker، واسم العيادة واللوجو (١٩٢ بكسل على الأقل) اترفعوا. "
             "وبعدهم اختيارات العيادة بلون أزرق (الطلبات، وقياسات البيت، ورفع النتايج، و«اسأل الدكتور»)، وكارت كل تخصص فيه دكتور شغال على لوحه: "
             "مقفول، ولا مفتوح ومستني اعتماد علامات الخطر، ولا جاهز. كل سطر جنبه «افتح» بيوديك مكان ظبطه. نفس الصفحة بتشتغل لأي دكتور أو مركز من غير تعديل. "
             "<b>«اسأل العيادة» عن تطعيم (٢٥ ديسمبر):</b> في إعدادات صفحة الأهل ← «اطلب من العيادة» علّم «💬 سؤال عن تطعيم». "
             "صفحة كل طفل بتعرض «💡 تطعيمات مناسبة لسن …»: لحد ٤ من اقتراحات البرنامج نفسها (نفس اللي الدكتور بيشوفه في ملف التطعيمات)، كل واحد بـ«بيحمي من» "
             "والأسماء التجارية اللي في العيادة، وجنبه «اسأل العيادة عن التطعيم ده». السؤال بيوصل الرسائل ← «العملاء المحتملين» بقناة «صفحة الأهل»، "
             "ومربوط بملف الطفل، وفيه زرار «رد واتساب برسالة جاهزة» تقراها وتغيّرها وتبعتها. الصفحة بتقول للأهل «اتبعت»، وبعدين «اتردّ عليكم» "
             "أو «اتحجز». مفيش رسالة بتطلع لوحدها. محتاج Worker نسخة pp-15. "
             "وفي شاشة المتابعة سطر «💡 اسأل العيادة عن تطعيم»: كام سؤال جه، وكام اترد عليه، وكام اتحجز، وكام اتطعّم خلال ٣٠ يوم "
             "(جرعة من نفس التطعيم اتدّت في العيادة، ومفيش حاجة بتتفترض)، وأكتر ٣ تطعيمات اتسأل عنها. "
             "وجنب «اتطعّم» الفلوس اللي جت من ورا ده، وزرارين تختار بيهم: «الجرعة بس» (سطر الجرعة في فاتورتها) "
             "أو «الزيارة كلها» (الفاتورة كلها بكل الخدمات، ناقص اللي اترجع)، والاختيار بيفضل محفوظ وبيطلع بيه ملف Excel. "
             "الفاتورة بتتحسب مرة واحدة، والجرعة اللي مالهاش فاتورة مابتتحسبش وبيتكتب عددها تحت. "
             "وطول ما «دعوة الموسم» شغّالة (الرسائل ← المناسبات ← «تطعيم موسمي»)، الطفل اللي أخد التطعيم الموسمي هنا وجه وقت جرعة السنة "
             "بيظهرله أول القسم بسطر «🍂 تذكير موسمي» وبنفس زرار «اسأل العيادة». "
             "وجدول «الأهل عملوا إيه» فيه عمود «اتعرض»: عدد الصفحات اللي كانت شغّالة في الفترة وعرضت الإجراء ده، علشان تعرف من كام عرضوا عليه كام عملوه. "
             "الصفحات اللي اتبعتت قبل التحديث ده بتظهر «—» لحد ما تتحدّث. "
             "وسطر «🔄 فتح تاني بعد التحديث»: الصفحات اللي اتبعتت تاني بحاجة جديدة (جرعة أو نتيجة) وكام منها الأهل فتحوها بعدها، من آخر «حدّث الأرقام». "
             "وكارت «على موبايلات الأهل»: كام موبايل حافظ الصفحة كأيقونة، وكام مرة اتفتحت منها، وكام مرة اتفعّلت البصمة، من الأول مش للفترة، وبيتحدّث مع «حدّث الأرقام». "
             "<b>شكل الصفحة الجديد (٢٦ ديسمبر، Worker نسخة pp-16):</b> الأهل بيدخلوا الصفحة علشان سؤال واحد: «ابني محتاج إيه وإمتى؟». "
             "علشان كده أول حاجة كارت «الجرعة الجاية» (التطعيم، والاسم التجاري، والجرعة كام من كام، والتاريخ و«بعد ٥ أيام»)، وتحته الميعاد الجاي، "
             "وبعده «جرعات فات ميعادها» بالبرتقالي و«جرعات جاية بعدها». ولو مفيش حاجة مستحقة: كارت أخضر «مفيش جرعات مستحقة دلوقتي». "
             "وبعدها «التطعيمات اللي خدها» بتلات أرقام (جرعة · تطعيم · سنة) وكارت لكل تطعيم. وكل الباقي سطر واحد مطوي بيتفتح بلمسة: "
             "التقييم (فوق، علشان الزيارة لسه طازة)، و«مطلوب للطفل»، وكروت التخصص، والمنحنى، والقياس من البيت، واسأل الدكتور، "
             "والتطعيمات الاختيارية، واطلب من العيادة. مفيش حاجة اتشالت، بس اترتبت. وصفحة العيلة: كارت لكل طفل تحت بعض، فيه اسمه الأول "
             "واسم أبوه وسنه وحالته («الجاية: ١٦ يناير» أو «جرعة فات ميعادها» أو «مفيش جرعات مستحقة»)، ودوسة على الكارت بتعرض تفاصيله. "
             "الطباعة بتفتح كل السطور المطوية، واللي قافل الحركة في موبايله مابيشوفهاش. والصفحة بتحسب «فات» و«جاية» بتاريخ موبايل الأهل، "
             "فلو اتفتحت بعد أسبوع من ما اتبعتت بتفضل صح. والـ Worker القديم بيفضل يعرض الصفحة بالشكل القديم لحد ما الـ IT يرفع pp-16. "
             "<b>والطفل اللي العيادة متابعاه في تخصص</b> (القلب، السكر، النوبات) بيتعرض له التخصص الأول ومفتوح، قبل التطعيمات: كارت ميعاد المراجعة "
             "(يوم أو «أي يوم من… لحد…»، و«بعد ١٢ يوم»، والفحوص المطلوبة)، وعلامات الخطر اللي الدكتور اعتمدها بالأحمر، والقياس اللي الدكتور طالبه من البيت. "
             "التخصص عمره ما بيتطوي، وكارت الطفل في صفحة العيلة بيكتب التخصص تحت اسمه. "
             "<b>المتابعة (٢٥ ديسمبر):</b> التقارير ← «📈 الأهل أونلاين — المتابعة» (والزرار في «🌐 الأهل أونلاين»)، للمدير. «حدّث الأرقام» بيسحب عدادات صفحة الأهل "
             "ويحفظها في البرنامج، لأن صفحة الأهل بتمسحها مع الصفحة. وبعدها: كام صفحة اتعملت واتفتحت (ومقارنة بالفترة اللي قبلها)، والفتح جه منين (الواتساب، والكود على الروشتة أو كارت العيلة، أو فتح مباشر)، "
             "والجهاز، والبلد والمدينة، وساعة الفتح بتوقيت العيادة، والأهل عملوا إيه من الصفحة واللي حصل في العيادة، ومحاولات الدخول الغلط وجنب كل واحدة «افتح الملف» علشان الرقم يتصلّح، "
             "والصفحات اللي لسه مااتفتحتش وجنبها «ابعتلهم تاني» على الواتساب. وزرار «Excel» بينزّل كل ده في ملف. وفي شاشة «صفحة الأهل» بتاعة كل طفل، كارت «📈 الصفحة اتفتحت إزاي» بأرقامه هو. مفيش IP ولا بيانات شخصية. "
             "<b>اسأل الدكتور (٢٤ ديسمبر):</b> المدير يفتحه من إعدادات صفحة الأهل ← «💬 اسأل الدكتور». في صفحة كل طفل بتظهر "
             "خانة سؤال (لحد ٥٠٠ حرف) وفوقها إنه مش للطوارئ، وسؤال واحد مفتوح للطفل. السؤال بيتشفّر على الموبايل وبيوصل «أسئلة الأهل» "
             "(من قايمة المرضى أو الجرس) لكل اللي عنده صلاحية الملف الطبي. الدكتور يكتب الرد ويدوس «ابعت الرد»، أو «محتاج يجي العيادة»، "
             "أو «اقفل» بسبب بيفضل جوه العيادة. الرد بيظهر في صفحة الطفل باسم الدكتور، وزرار «بلّغ الأهل» بيفتح رسالة واتساب جاهزة. محتاج Worker نسخة pp-11. "
             "<b>متابعة السكر في صفحة الأهل (٢٤ ديسمبر):</b> من لوح «الغدد الصماء والسكر» في شاشة الكشف ← «اللي الأهل بيشوفوه» "
             "(أو إعدادات صفحة الأهل). دكتور الغدد بس اللي يفتح القسم ويعتمد علامات الخطر، والمدير يقفل بس. القسم بيظهر لطفل "
             "مكتوب له «السكر النوع الأول» أو «النوع الثاني» في قايمة المشاكل (بزرار الحالة في اللوح) ونشطة: الحالة، وآخر HbA1c "
             "اتكتبت نتيجته برقمه ويومه. علامات الخطر مسودة من صفحات CDC من غير أرقام سكر، ومابتظهرش لحد غير بعد الاعتماد. "
             "<b>قراءات البيت لطفل القلب (٢٣ ديسمبر):</b> من «اللي الأهل بيشوفوه» في كارت القلب ← «قراءات من البيت»، دكتور القلب "
             "يختار: «علامات لاحظوها» (قايمة زي النهجان والعرق وقت الرضاعة، الأهل يعلّموا اللي حصل) و/أو «التشبّع في البيت»، "
             "واللي بيتسأل بس للطفل اللي الدكتور كتبله «التشبّع المستهدف» في لوح القلب. القراية بتوصل «قراءات من الأهل» "
             "جنب التشبّع المستهدف، وماتتكتبش في لوح القلب غير لما حد يأكدها: العلامة «نعم» بيوم القياس، والتشبّع في خانة "
             "«التشبّع في البيت» لوحدها، فمابتشغّلش تنبيه تشبّع العيادة. البرنامج مابيحكمش على القراية، ولو الأهل علّموا "
             "علامة الصفحة بتفكّرهم بسطور «كلّموا الدكتور على طول» اللي الدكتور اعتمدها. محتاج Worker نسخة pp-10. "
             "<b>«من البيت» في شاشة الكشف (٢٣ ديسمبر):</b> لطفل الأهل بعتوله قراءات قلب، الكشف بيبدأ بكارت فيه اللي اتأكد من آخر "
             "زيارة (أو آخر ٩٠ يوم لو دي أول زيارة): كل علامة الأهل علّموها، كام مرة وآخر مرة، والتشبّع: آخر قراية وأقل قراية "
             "وعددهم، وكام واحدة منهم تحت التشبّع المستهدف اللي الدكتور كتبه. واللي لسه مستني تأكيد بيظهر عدد بس، وزرار "
             "لصندوق القراءات. الأرقام زي ما الأهل بعتوها، والبرنامج مابيحكمش عليها. "
             "<b>«من… لحد…»:</b> لما القاعدة تقول مدى (زي «كل ٦–١٢ شهر») والدكتور يدوس «موافق»، الرد بيحفظ المدى كله: "
             "الكشف بيقول «الفترة مفتوحة لحد …»، والطفل مابيتحسبش متأخر غير لما المدى يخلص، وصفحة الأهل بتكتب «أي يوم من … لحد …». "
             "ولو الدكتور كتب يوم بنفسه، بيفضل يوم واحد.",
             "<b>A child's parents' page</b> (The child's vaccines → «Parents' page online»): «Make the parents' page» uploads an "
             "encrypted page with the vaccines given (by the brand recorded), what is left of courses begun here, the next dose, "
             "the last weight and the next appointment; it opens with the date of birth and the last 4 digits of any number "
             "registered for the family. The code, the link and a WhatsApp message without the secret are shown, and «Close the "
             "page» takes it down. When the child has a page, the vaccination certificate's code opens it, refreshed first. "
             "Nothing leaves on its own. <b>Growth charts (22 Dec):</b> when the clinic runs the growth module, the page carries "
             "the weight, height and head circumference charts (head circumference only when there are readings of it), with "
             "the same reference, corrected age and points as the growth screen, and the birth weight as a hollow dot at zero. "
             "The family can print them or save them as PDF from the page. For them to show, the IT updates the Worker to "
             "version pp-5 or later (the setup says «outdated» until it is). "
             "<b>Measurements from home (22 Dec):</b> when turned on in the parents' page settings → «Measurements from home» "
             "(weight only by default; height and head circumference can be added), the family types a measurement and its day "
             "on the page, and it reaches «Readings from families» (growth, a button on the patients list with how many are "
             "waiting, and a line on the child's chart). It is not in the file or the chart until a nurse or a doctor presses "
             "«Confirm»; it is then a measurement marked «At home» and a square on the chart. Until then, only the family's page "
             "draws it on the chart, as an orange «for now» diamond apart from the child's line (the program's chart does "
             "not). «Turn down» keeps the reason and takes it off their page. The "
             "last clinic measurement sits beside each one, and the red mark is only for a number beyond the World Health "
             "Organization's limits of the impossible for the age. Needs Worker version pp-6. "
             "<b>Order results from the parents' page (22 Dec):</b> when turned on in the parents' page settings → «Order results "
             "from the parents' page», tests and scans the doctor asked for «done outside» show on the family's page under "
             "«📎 Asked for your child» (name, doctor, day, place), each with «Upload the result»: a photo or a PDF, up to 8 files. "
             "The phone shrinks the photo and seals the file; the program takes it and files it on the order itself, so it shows "
             "in «Results that came back» for the doctor who asked, marked «the parents' page». A file writes no result: the doctor "
             "reads it (the assistant can read the values or the report as a proposal), writes and saves. The page tells the "
             "family «Uploaded», then «With the doctor», then «The doctor has seen it». Needs Worker version pp-7. "
             "<b>Save to phone and fingerprint (23 Dec):</b> a child's or a family's page has «📲 Save to phone»: Android shows "
             "its install box, an iPhone shows 3 steps from the Share button, and inside WhatsApp it asks them to open the page "
             "in the browser first. The icon is the clinic's logo on a white square, or a ready square icon uploaded in the same card; the same "
             "icon goes on the program's desktop shortcut from tools.bat → 12 (it makes data\\pediapro.ico and changes the "
             "picture of the «PediaPro» shortcut without changing its address). The name under it is set in the parents' "
             "page settings → «📲 The icon on the phone» (with a preview on a light and a dark phone, and «Show the numbers»: "
             "how many phones saved the page, opens from the icon, fingerprints turned on — no names). After the family opens "
             "with the date of birth, the page asks «Open this page next time with your fingerprint or face?» — the fingerprint "
             "never leaves the phone or reaches the clinic; it takes the place of «Remember me», and «Forget this phone» clears "
             "both. A phone that can't do it is not asked, nor is a page opened with a code. Needs Worker version pp-8. "
             "<b>Last measurement, the warning and the seasons (28 December):</b> at the top of the child's page a «📏 Last "
             "measurement» card: weight, height and head size from the last visit, each on a bar from «Less» to «More», the green "
             "middle the normal range for age (the prescription's own reckoning: the percentile and Z from the program as they are); "
             "inside the green it says «In the normal range for age», outside it «The doctor follows this with you». In the parents' "
             "page settings → «A warning at the top of the child's page» you choose to show the allergies written on the file "
             "(e.g. «milk allergy») and/or the problems still open on the problem list, in a red box first on the page — both off "
             "until the clinic ticks them, and gone at the page's next update once the doctor closes the problem or clears the "
             "allergy. The page now wears the clinic's colour and logo throughout, comes in with a little movement (the logo, then "
             "the name and the card), and the seasons on «Website» → «Seasons» (Ramadan, the Eids, Christmas, New Year and the rest) "
             "show on top of the parents' page between the same dates with the same movement; saving the seasons sends them there "
             "by itself. Needs Worker version pp-20. "
             "<b>Heart follow-up on the family's page (23 Dec):</b> from «Heart follow-up table» → «What the family sees» "
             "(or the parents' page settings), a doctor who works the heart panel turns on «❤️ Heart follow-up» on the page of "
             "every child with a defect: the heart review date if the doctor set it or agreed to the suggestion (the suggestion "
             "alone is not shown), and the tests the rule asks for. The warning signs: the program brings a draft from CDC's "
             "pages, each line with its source; the doctor adds, removes and saves a draft, then ticks that it was reviewed and "
             "approves it. No family sees a line before it is approved, and the page says who approved it and when. Older "
             "versions are kept. The family's cards live in their own file (parents_cards.json), apart from the doctor's. "
             "<b>«Ask for an appointment» from the family's page (23 Dec):</b> in the parents' page settings → «Ask the clinic», "
             "tick «Ask for an appointment». The family presses it, and the request goes into «Appointment requests», marked "
             "«Parents' page», like any other: it takes nobody's slot, and the reception (or the doctor, where their approval is "
             "on) books it. A child with a heart review a doctor dated asks for that day. The page then says «Booked ✅» with the "
             "day and time, or «Please call the clinic» if it was declined or the appointment cancelled (the reason stays in the "
             "clinic). Needs Worker version pp-9. "
             "<b>Online payment for requests: InstaPay and wallet (26 Dec):</b> in the parents' page settings → «Parents' requests» → "
             "«Online payment»: tick it and write the InstaPay address and/or the wallet number and the name the family will see "
             "(off until you turn it on, and needs finance). Then every paid request (certificate, report) shows «💳 Pay online» on "
             "the page: the amount, the address or number with a copy button, and the request's code (like R12) to write in the "
             "transfer note; the family picks the method and writes the transaction number. The request reaches «Parents' requests» "
             "with a yellow line «Online payment waiting» showing the method, transaction number, amount and code. Whoever takes "
             "money looks in the InstaPay or wallet app: if the money is there they press «Arrived», and the program makes the "
             "request's bill and records the payment on it with the method and transaction number; a request that waits for payment "
             "can then be issued, and the page says «Paid ✅». If not, «Not arrived», and the page tells the family the transfer did "
             "not arrive and asks them to pay again. The program never confirms a payment on its own, and everything is logged. "
             "Needs Worker version pp-17. "
             "<b>Booking deposit (27 Dec):</b> in the same settings, the «Ask for an appointment» row: pick «With an online deposit» "
             "and the consultation service, and type the deposit (empty means the whole visit). The deposit goes into the patient's "
             "account, not a bill, so when the visit happens you tick «Use the family's credit» at the till and it comes off. From the "
             "parents' page, the booking request shows «Pay online» like other requests; «I paid» reaches «Parents' requests» and "
             "«Arrived» puts it in the account. For any other booking (WhatsApp, phone or the website): in «Appointment requests» the "
             "request has a «Deposit» button with «Send how to pay on WhatsApp» (a ready message with the amount, the address and the "
             "code, like B15) and «Record the deposit» for whoever takes money, once they saw it arrive. The request then shows "
             "«Deposit paid»; if it is declined or the appointment cancelled, «Deposit in the patient's account — hand it back» links "
             "to the account. "
             "<b>Payment details on the website's booking form (27 Dec):</b> when «Clinic website» is on, after «Publish to the "
             "site» the booking form on the website shows, right under «Your request arrived», the deposit, InstaPay or the wallet "
             "with a «Copy» button, and the name, and asks the family to write the phone number they booked with in the transfer "
             "note (the site does not know the booking's code yet). In «Appointment requests» a website request tells you to look "
             "for the phone in the bank app. It shows only when «With an online deposit» is chosen and online payment is on. The site's "
             "Worker now serves site.js itself: the website's pages load it once from the Worker's address "
             "(<code>&lt;script src=\"https://&lt;the Worker&gt;/site.js\" defer&gt;</code>), and every later update arrives "
             "with the Worker upload, without touching the website. "
             "<b>Glucose device report (24 Dec):</b> the diabetes doctor ticks «Ask the family for the glucose device report» on the "
             "«Diabetes follow-up» card. The page of each child the card applies to shows a «🩸 Glucose device report» line, and the family "
             "uploads the last 14 days' report from the device's app (PDF or a picture). On the visit, the «Endocrinology & diabetes» panel has a "
             "«Glucose device report» button that opens the report beside its boxes. «Let the assistant read the numbers» copies what is printed; "
             "after checking, «Put in the panel» writes the time in range into «Readings in range». Needs «results from families» on and Worker pp-12. "
             "<b>Typed glucose readings (24 Dec):</b> on the same «Diabetes follow-up» card, the diabetes doctor ticks «Ask the family for "
             "typed glucose readings». The child's page shows five boxes by time of day (fasting / before lunch / before dinner / bedtime / at "
             "night) in mg/dL, and the family types the meter's reading as it showed. It reaches «readings from families», where someone in the "
             "clinic confirms or turns it down; then the visit's «From home since the last visit» card shows, for each time, how many, the last, "
             "the lowest and the highest. It is not written into the panel, and the program works out no average or «time in range» from it. "
             "Needs Worker version pp-13. "
             "<b>Seizure diary (24 Dec):</b> the neurology doctor turns on the «Seizure follow-up» card from the neurology panel "
             "(«What the family sees»). The page of each child with «Epilepsy» or «Recurrent febrile seizures» on the problem list shows the "
             "condition and the last seizure date as the clinic wrote it; the «call an ambulance» signs (from CDC's seizure first aid page) show "
             "only once the doctor approves them. With «Ask the family for a seizure diary» ticked, the family records the day, how many, the "
             "longest in minutes and whether the rescue medicine was given. It is confirmed in «readings from families», then listed day by "
             "day in the visit's «From home» card. It is not written into the panel and nothing is worked out from it. Needs Worker pp-14. "
             "<b>Before you start (24 Dec):</b> the first card in Settings → «🌐 Parents online» says what the clinic still has to do "
             "before families get the link, in order: the address and key in clinic.env, «Test the connection» passed on the latest Worker "
             "version, and the clinic's name and logo (at least 192 pixels) sent. Then the clinic's own choices in blue (requests, home "
             "measurements, uploads, «Ask the doctor»), and the card of each specialty a doctor here works: off, on and waiting for its "
             "warning signs to be approved, or ready. Each row has «Open» to where it is set. The same page works for any doctor or centre unchanged. "
             "<b>«Ask the clinic» about a vaccine (25 Dec):</b> in the parents' page settings → «Ask the clinic», tick «💬 Question about a vaccine». "
             "Every child's page then shows «💡 Vaccines suited to …'s age»: up to 4 of the program's own suggestions (the same the doctor sees in the "
             "vaccination file), each with what it protects against and the clinic's brands, and «Ask the clinic about this vaccine» beside it. The question "
             "reaches Messages → «Leads» on the «parents' page» channel, linked to the child's file, with «Reply on WhatsApp (ready message)» to read, "
             "change and send. The page tells the family «Sent», then «Answered» or «Booked». Nothing is sent on its own. Needs Worker version pp-15. "
             "The follow-up screen has a «💡 Ask the clinic about a vaccine» line: how many asked, were answered, booked, and vaccinated within 30 days "
             "(a dose of the same vaccine given at the clinic — nothing is assumed), and the 3 vaccines asked about most. "
             "Next to «vaccinated», the money that came of it, with two buttons to choose: «The dose only» (the dose's line on its bill) "
             "or «The whole visit» (the whole bill with every service, less what went back); the choice is kept and the Excel file uses it. "
             "A bill counts once, and a dose with no bill is not counted — how many is written underneath. "
             "While the season message is on (Messages → Occasions → «Seasonal vaccine»), a child who had the seasonal vaccine here and is due "
             "this year sees it first in that section, with a «🍂 Seasonal reminder» line and the same «Ask the clinic» button. "
             "The «What families did» table has a «Shown» column: how many pages up during the period offered that action, so you see how many did it "
             "out of how many were offered it. Pages sent before this update show «—» until they are updated. "
             "The «🔄 Opened again after an update» line: pages sent again with something new (a dose or a result) and how many the family opened "
             "after that, as of the last «Update the numbers». "
             "The «On families' phones» card: how many phones saved the page as an icon, how often it was opened from it, and how often the fingerprint "
             "was turned on — totals since the start, not for the period, updated with «Update the numbers». "
             "<b>The page's new look (26 Dec, Worker version pp-16):</b> families open the page for one question: «what does my child need, and when?». "
             "So it leads with a «Next dose» card (the vaccine, the brand, dose n of m, the date and «in 5 days»), the next appointment under it, "
             "then «Missed doses» in orange and «Later doses». With nothing due, a green «No doses due right now» card. Then «Vaccines given» with "
             "three numbers (doses · vaccines · years) and a card per vaccine. Everything else is one folded line, opened with a touch: the survey "
             "(high, while the visit is fresh), «Needed for the child», the specialty cards, the chart, home readings, ask the doctor, optional "
             "vaccines and ask the clinic. Nothing was removed, only ordered. A family page has one card per child, one under the other: first and "
             "father's name, age and status («Next: 16 Jan», «1 missed dose» or «Nothing due»); a tap shows that child. Printing opens every fold, "
             "and whoever turned motion off sees none. Missed and coming are worked out by the family's phone date, so a page opened a week late is "
             "still right. An older Worker keeps showing the old layout until the IT uploads pp-16. "
             "<b>A child the clinic follows for a specialty</b> (heart, diabetes, seizures) gets it first and open, before the vaccines: a review-day card "
             "(a day or «any day from… to…», «in 12 days», the tests), the warning signs the doctor approved in red, and the readings the doctor asks for "
             "from home. A specialty is never folded, and the child's card on a family page names it under the name. "
             "<b>Follow-up (25 Dec):</b> Reports → «📈 Parents online — follow-up» (and its button in «🌐 Parents online»), for the administrator. «Update the numbers» copies the parents' page counts "
             "into the program, because the page deletes them with itself. Then: pages made and opened (against the period before), where they were opened from (WhatsApp, the code on the prescription or family card, or direct), "
             "the device, country and city, the hour in clinic time, what families did from the page and what came of it here, wrong tries each with «Open the file» so the number is fixed, "
             "and pages never opened with «Send again» on WhatsApp. «Excel» downloads all of it as a file, and each child's parents' page screen has a «📈 How the page was opened» card with that child's own numbers. No IP and no personal data. "
             "<b>Ask the doctor (24 Dec):</b> the administrator turns it on in the parents' page settings → «💬 Ask the doctor». Every "
             "child's page then has a question box (up to 500 characters) with a line saying it is not for emergencies, one open question "
             "per child. The question is encrypted on the phone and reaches «Parents' questions» (from the patients list or the bell) for "
             "everyone with the medical file. The doctor writes a reply and presses «Send the reply», or «Needs to come in», or «Close» "
             "with a reason kept inside. The reply shows on the child's page under the doctor's name, and «Tell the family» opens a ready "
             "WhatsApp message. Needs Worker version pp-11. "
             "<b>Diabetes follow-up on the parents' page (24 Dec):</b> from the «Endocrinology & diabetes» panel on the visit "
             "screen → «What families see» (or the parents' page settings). Only an endocrinology doctor turns the section on and "
             "approves the warning signs; the administrator can only turn it off. It shows for a child with «Type 1» or «Type 2 "
             "diabetes» on the problem list (from the panel's condition button), active: the condition, and the latest resulted "
             "HbA1c with its day. The warning signs are a draft from CDC pages with no glucose numbers, shown to no one before approval. "
             "<b>Home readings for a heart child (23 Dec):</b> from the heart card's «What families see» → «Readings from home», "
             "the heart doctor chooses «Signs they noticed» (a list such as breathlessness and sweating while feeding; the family "
             "ticks what happened) and/or «Saturation at home», which is asked only for a child the doctor wrote a «target "
             "saturation» for on the heart panel. A reading reaches «Readings from families» beside that target, and goes onto the "
             "heart panel only once someone confirms it: each sign as «yes» on the day measured, and the saturation in its own "
             "«Saturation at home» field, so it does not set off the clinic's saturation alert. The program does not judge a "
             "reading; when a sign is ticked, the page points the family to the «Call the doctor straight away» lines the doctor "
             "approved. Needs Worker version pp-10. "
             "<b>«From home» on the visit screen (23 Dec):</b> for a child whose family sent heart readings, the visit opens "
             "with a card of what was confirmed since the last visit (or the last 90 days for a first visit): each sign the "
             "family ticked, how many times and the last day, and the saturation: the latest, the lowest, how many, and how "
             "many were under the target saturation the doctor wrote. What still waits for confirmation is only a count, "
             "with a button to the readings inbox. The numbers are as the family sent them; the program does not judge them. "
             "<b>«From… to…»:</b> when the rule gives a range (such as «every 6–12 months») and the doctor taps «Accept», the "
             "answer keeps the whole range: the visit says «open until …», the child is late only once the range ends, and "
             "the parents' page says «any day from … to …». A day the doctor types stays one day."),
            ("<b>صفحة الروشتة للأهل</b> (الروشتة ← «صفحة الروشتة للأهل»، لما صفحة الأهل تكون متظبطة): بترفع الروشتة زي ما "
             "الدكتور كتبها — الأدوية اللي بتتطبع بجرعتها ومدتها وتعليماتها — في صفحة متشفّرة لوحدها، وبعدها كود بيطلع على الروشتة "
             "المطبوعة يفتحها بتاريخ الميلاد وآخر ٤ أرقام. و«ابعت للأهل» على الواتساب بيبعت لينك الصفحة دي بدل لينك العيادة. "
             "«اقفل الصفحة» بيشيلها.",
             "<b>The prescription page for the family</b> (The prescription → «Prescription page for the family», once the "
             "parents' page is set up): uploads the prescription as the doctor wrote it — the printed medicines with dose, "
             "duration and instructions — as its own encrypted page; a code then prints on the paper and opens it with the date "
             "of birth and the last 4 digits. «Send to the family» on WhatsApp sends this page's link instead of the clinic's. "
             "«Close the page» takes it down."),
            ("<b>التقارير والتحاليل على صفحة الأهل</b>: لما صفحة الأهل تكون متظبطة، تقرير التقييم بعد اعتماد الدكتور، ونتايج "
             "التحاليل بعد ما الدكتور يدوس «شُفتها»، بيروحوا للأهل صفحة على النت بتتفتح بتاريخ الميلاد وآخر ٤ أرقام، والتقرير "
             "جوّاها زي ما العيادة بتطبعه. نسخة الدكتور المحوِّل بتروح زي الأول، ولو الصفحة ما ردّتش بيتبعت بالطريقة القديمة.",
             "<b>Reports and results on the parents' page</b>: once the parents' page is set up, an assessment report after "
             "the doctor approved it, and lab results after the doctor pressed «Seen», reach the family as a page online that "
             "opens with the date of birth and the last 4 digits, with the report inside as the clinic prints it. The "
             "referring doctor's copy goes as before, and if the page does not answer it is sent the old way."),
            ("<b>صفحة العيلة</b> (تطعيمات الطفل ← «صفحة العيلة»، أو من صفحة الأهل للطفل): لينك واحد للأهل فيه كل أطفالهم، "
             "بيتفتح بتاريخ ميلاد أي طفل منهم وآخر ٤ أرقام من موبايل حد من الأهل (رقم المراهق نفسه مابيفتحش صفحة إخواته). "
             "الافتراضي إن الصفحة فيها الأطفال اللي صفحتهم شغالة بس، ومن إعدادات «الأهل أونلاين» تقدر تخليها لكل أطفال العيلة "
             "لعدد أيام، أو تخلي الدخول بكود ٦ أرقام في رسالة الواتساب. «شيله من الصفحة» بيشيل طفل منها، و«كود جديد» بيوقف القديم. "
             "ولما رقم حد من الأهل يتزوّد أو يتغيّر أو يتشال، الصفحات الشغالة بتترفع تاني بالأرقام الجديدة، والرقم اللي اتشال مابقاش يفتح.",
             "<b>The family page</b> (The child's vaccines → «Family page», or from the child's parents' page): one link for "
             "the parents with all their children on it, opened with any of the children's date of birth and the last 4 "
             "digits of a parent's mobile (a teenager's own number does not open the brothers' and sisters' page). By "
             "default it carries only the children whose own page is up; in «Parents online» settings it can carry every "
             "child of the family for a number of days, or open with a 6-digit code in the WhatsApp message. «Take off the "
             "page» removes a child, and «New code» stops the old one. When a parent's number is added, changed or removed, "
             "the pages that are up are sent again for the numbers as they are, and a removed number no longer opens them."),
            ("<b>طلبات الأهل</b> (المرضى ← «طلبات الأهل»، أو من جرس التنبيهات، أو من صفحة الأهل للطفل): من إعدادات "
             "«الأهل أونلاين» ← «طلبات الأهل» افتح اللي عايزه (شهادة تطعيمات، تقرير تطعيمات، تقرير طبي)، وكل نوع مجاني أو خدمة "
             "من قايمة الخدمات بسعرها، والدفع بعدين أو قبل الاستلام. يظهر للأهل زرار «اطلب من العيادة» في صفحة الطفل والعيلة، "
             "والطلب بيوصل البرنامج كل ٥ دقايق (أو بزرار «اسحب الطلبات دلوقتي»). «إصدار» بيقفل الطلب ويفتح الشهادة، والتقرير "
             "الطبي بيفتح فورمة الدكتور ويتقفل لوحده لما الدكتور يصدر «تقرير الزيارة». الطلب المدفوع بيعمل فاتورة مش مدفوعة، "
             "واللي «بعد الدفع» مابيتصدرش غير لما الخزنة تسجّل الدفع. والصفحة بتكتب للأهل «جاهز ✅»، و«بلّغ الأهل» بيفتح رسالة واتساب.",
             "<b>Parents' requests</b> (Patients → «Parents' requests», or from the bell, or from the child's parents' page): "
             "in «Parents online» settings → «Parents' requests» turn on what you want (vaccination certificate, vaccination "
             "report, medical report), each free or a service from the price list, paid later or before collecting. Families "
             "see an «Ask the clinic» button on the child's and the family page, and requests reach the program every 5 "
             "minutes (or with «Collect requests now»). «Issue» closes the request and opens the certificate; a medical report "
             "opens the doctor's form and closes on its own when the doctor issues a «visit report». A paid request opens an "
             "unpaid invoice, and one set to «after paying» is not issued until the cashier records the payment. The page "
             "tells the family «Ready ✅», and «Tell the family» opens a WhatsApp message."),
            ("<b>اعتذار الطبيب</b> (مواعيد ← «إعادة الحجز بأولوية»، والإعدادات في آخر الصفحة للمدير): مقفول لحد ما "
             "تفتحه. «اسأل قبل ما تبعت»: لما تضيف إجازة أو استراحة لطبيب وفيه أطفال حاجزين فيها، شاشة الاعتذار بتفتح "
             "وفيها مين محجوز والميعاد المقترح لكل واحد، تشيل العلامة من اللي مش عايز تبعتله وتدوس «ابعت». «ابعت "
             "لوحدها»: الاعتذار بيتبعت أول ما الإجازة تتحفظ. الطريقة: «نحجزلهم أقرب ميعاد فاضي» (محجوز للأسرة ٢٤ "
             "ساعة أو اللي تحدده؛ «أكّد» على الواتساب بيثبّته، ولو ماردّوش الميعاد بيرجع متاح وهم أول القائمة) أو "
             "«نطلب منهم يحجزوا تاني بأولوية» (الحجز يتلغي وهم أول القائمة). في القائمة: «أكّدوا»، «افتح اليوم» "
             "علشان تحجز، «اتحجزله»، «مش عايزين ميعاد». اللي مالوش رقم بيظهر علشان تكلّمه، والجرس بيقول لما "
             "حد وقته خلص. نص الرسالتين من «قوالب الرسايل».",
             "<b>Doctor's apology</b> (Appointments → «Priority rebooking»; the settings at the foot of the page, for the "
             "administrator): off until you turn it on. «Ask before sending»: when you add time off or a break for a "
             "doctor over bookings, the apology screen opens with who is booked and the proposed time for each; untick "
             "anyone you don't want told and press «Send». «Send by itself»: the apology goes as soon as the time off is "
             "saved. The way: «Keep the nearest free time» (kept for the family 24 hours, or what you set; «confirm» on "
             "WhatsApp keeps it, no answer and it goes back to everybody while they stay first on the list) or «Ask them "
             "to book again, with priority» (the booking is let go and they are first on the list). On the list: "
             "«Confirmed», «Open the day» to book, «Booked», «No new time». A family with no number shows so you can "
             "call, and the bell says when a kept time ran out. Both messages' wording is in the message templates."),
            ("<b>رسائل الأطباء</b> (مواعيد ← «رسائل الأطباء»، وبتتشغل من إعدادات اعتذار الطبيب للمدير): مقفولة لحد ما "
             "تفتحها. لما طبيب يبعت لواتساب العيادة من رقمه المسجّل في المستخدمين إنه «معتذر» أو «مش هييجي»، البرنامج "
             "بيقرا الأيام من الرسالة (النهارده، بكرة، السبت، ٥/١، ٥ يناير، من … لحد …، ومن الساعة كذا لكذا)، ولو "
             "مافهمش اليوم والعيادة عندها ذكاء اصطناعي بيسأله، والاقتراح ده بيتعلّم عليه. الرسالة بتظهر في الجرس وفي "
             "الصفحة ومعاها عدد المحجوزين في كل يوم. مفيش حاجة بتتسجّل لوحدها: تراجع اليوم وتعدّله لو لازم وتدوس "
             "«سجّل الإجازة»، وساعتها الإجازة بتتحفظ والاعتذار بيمشي زي ما العيادة مختارة. «مش إجازة» بتشيلها من غير "
             "ما تسجّل حاجة، والطبيب مابيوصلوش رد «العيادة مقفولة».",
             "<b>Doctors' messages</b> (Appointments → «Doctors' messages»; turned on in the doctor's apology settings, for "
             "the administrator): off until you turn it on. When a doctor writes to the clinic's WhatsApp from their own "
             "number, as saved in Users, that they are «sorry» or «won't be in», the program reads the days from the "
             "message (today, tomorrow, Saturday, 5/1, 5 January, from … to …, and from one hour to another); if it "
             "cannot read a day and the clinic has AI set up, it asks the AI, and that suggestion is marked. The message "
             "shows in the bell and on the page with how many are booked each day. Nothing is saved by itself: check "
             "the day, correct it if needed and press «Save the time off»; the time off is then saved and the apology "
             "goes as the clinic chose. «Not time off» removes it without saving anything, and the doctor never gets "
             "the «clinic is closed» reply."),
            ("<b>«بوابة الأهل» من الواتساب</b> (الإعدادات ← «الأهل أونلاين» ← «بوابة الأهل من الواتساب»، والطلبات في "
             "المرضى ← «طلبات الأهل» وفي جرس التنبيهات): ولي الأمر يكتب «بوابة الأهل» على واتساب العيادة، أو يدوس «اطلب رابط "
             "صفحتك» في الموقع فيفتحله الواتساب على جملة مؤدبة جاهزة («السلام عليكم، من فضلكم ابعتولي رابط بوابة الأهل…»، "
             "مكتوبة في نفس الإعدادات ومعاها اللينك اللي يتحط على الزرار). البرنامج بيفهم الكلمتين لوحدهم أو أي جملة "
             "قصيرة بتطلب رابط البوابة؛ اللي بيشتكي منها («البوابة مش بتفتح») بيروح لحد من الاستقبال. «تلقائي للأرقام المسجّلة»: لو الرقم رقم ولي أمر في ملف عيلة "
             "واحدة، البرنامج يبعت رابط صفحة العيلة على طول على نفس الرقم، ومعاه إزاي يفتحها وإزاي يحفظها على الآيفون "
             "والأندرويد زي التطبيق، والرقم مكتوب بأول ٣ أرقام بس (آخر ٤ هم مفتاح الصفحة فعمرهم ما بيظهروا). «بموافقة "
             "الاستقبال»: البرنامج يرد «وصل طلبكم» والطلب يستنى «ابعت الرابط». الرقم اللي مش مسجّل بيتقاله يبعت اسم الطفل "
             "وتاريخ ميلاده، وعمره ما بيتبعتله رابط: الاستقبال يربط الرقم بالملف أو يصحّح رقم ولي الأمر ويدوس «دوّر تاني». "
             "الرد التلقائي محتاج الواتساب يكون «أوتوماتيك»، وطلب واحد بس لكل رقم كل نص ساعة.",
             "<b>«Parents portal» on WhatsApp</b> (Settings → «Parents online» → «Parents portal on WhatsApp»; requests on "
             "Patients → «Parents' requests» and in the bell): a parent writes «Parents portal» (in Arabic or English) to the clinic's "
             "WhatsApp, or presses «Get your page link» on the website, which opens WhatsApp on a polite sentence ready to send "
             "(shown in the same settings with the link to put on the button). The program understands the two words alone or "
             "any short sentence asking for the portal's link; a complaint about it («the portal won't open») goes to a person. «Automatic for "
             "numbers on file»: if the number is a parent's number on exactly one family's file, the program sends the family "
             "page at once to that same number, with how to open it and how to keep it on an iPhone or Android like an app; "
             "the number is written by its first 3 digits only (the last 4 open the page, so they never appear). «Reception "
             "approves»: the program answers «your request arrived» and the request waits for «Send the link». A number not "
             "on file is asked for the child's name and date of birth and is never sent a link: reception links the number to "
             "the file or corrects the parent's number, then presses «Look again». Automatic answers need WhatsApp on "
             "«automatic», and a number is answered once per half hour."),
            ("<b>القنوات</b> (خدمة العملاء ← «القنوات»): علّم على القنوات اللي "
             "العيادة بتستخدمها بس. القناة اللي مش متربطة بتشتغل تسجيل يدوي "
             "بمصدرها.",
             "<b>Channels</b> (Customer service → «Channels»): tick only the "
             "channels the clinic uses. A channel not connected works as "
             "logging by hand with its source."),
            ("<b>التليفون والسنترال</b> (الصندوق ← «المكالمات» ← «إعداد التليفون "
             "والسنترال»، لصاحب صلاحية إعداد القنوات): شغّل التليفون، واعمل مفتاح "
             "وحطه في السنترال، واكتب كل موظف بيرد على أنهي داخلي. أي سنترال بيكلّم "
             "عنوان ويب لما المكالمة ترن أو تترد أو تخلص بيتربط (Asterisk/FreePBX، "
             "3CX، Yeastar…). لما مكالمة ترن، صاحب الداخلي بيشوف تحت الشاشة مين "
             "بيتصل: الأطفال على الرقم، والحجز الجاي، وحالة التحاليل (من غير قيم)، "
             "والمتبقي — كل حاجة بصلاحياته هو. شاشة «المكالمات» فيها السجل، "
             "و«مكالمات فاتت ولسه محدش رجّعلها» بزرار اتصال و«رجّعت الاتصال». "
             "المكالمة الفايتة بتطلع من القايمة لوحدها لو نفس الرقم اتكلم بعدها. "
             "<u>مفيش تسجيل صوت</u> — ده محتاج إعلام المتصل وموافقته.",
             "<b>Telephone & switchboard</b> (Inbox → «Calls» → «Telephone & "
             "switchboard setup», for whoever may set up channels): turn the "
             "telephone on, make a key and put it in the switchboard, and write "
             "which extension each person answers. Any switchboard that calls "
             "a web address when a call rings, is answered or ends can be wired "
             "(Asterisk/FreePBX, 3CX, Yeastar…). When a call rings, whoever's "
             "extension it is sees at the bottom of the screen who is calling: "
             "the children on the number, the next booking, tests' state (no "
             "values) and the balance — each by their own permissions. «Calls» "
             "has the log, and «Missed calls not yet returned» with a call "
             "button and «Called back». A missed call leaves the list on its "
             "own when the same number gets through later. <u>No sound is "
             "recorded</u> — that needs the caller told and agreeing."),
            ("<b>ربط الحسابات</b> (للمدير): تطبيق Meta بتاع العيادة لصفحة فيسبوك "
             "وإنستجرام (مربوط بالصفحة، أو من غير صفحة بتسجيل دخول إنستجرام "
             "ومفتاح بيتجدد لوحده كل ٦٠ يوم)، بوت تليجرام بزرار «اربط تليجرام»، تطبيق "
             "تيك توك باسم المؤسسة («اربط حساب تيك توك» ثم «فعّل استقبال "
             "الرسايل»)، وصندوق الإيميل (IMAP/SMTP بكلمة سر، أو بتسجيل دخول "
             "Google أو Microsoft بتطبيق المؤسسة و«ربط صندوق الإيميل»). "
             "المفاتيح بتتحفظ ومش بتظهر تاني. وكل منصة ليها شروطها مكتوبة جنبها.",
             "<b>Connecting accounts</b> (admin): the clinic's Meta app for "
             "its Facebook Page and Instagram (linked to the Page, or with no "
             "Page through Instagram Login, its key renewed every 60 days), the "
             "Telegram bot with «Connect Telegram», the organisation's own "
             "TikTok app («Connect the TikTok account», then «Turn on "
             "receiving messages»), and the mailbox (IMAP/SMTP with a "
             "password, or by signing in with Google or Microsoft through the "
             "organisation's own app and «Connect the mailbox»). Keys are "
             "saved and never shown again; each platform's conditions are "
             "written beside it."),
            ("<b>صفحة «اطلب موعد» العامة</b>: مقفولة لحد ما تفتحها. بتكتب طلب "
             "في الطابور العادي وبتقول للأهل «طلبك وصل وهنكلمك» — عمرها ما "
             "بتقول «اتحجزلك» — ولو كلامهم فيه طوارئ بتقولهم فوراً يتصلوا أو "
             "يروحوا الطوارئ.",
             "<b>The public «Request an appointment» page</b>: closed until "
             "you open it. It writes a request into the ordinary queue and "
             "tells the family «your request arrived, we will call» — never "
             "«booked» — and if their words sound urgent it tells them at "
             "once to call or go to the emergency department."),
            ("<b>إدارة موقعك</b> — لعيادة عندها موقع بتاعها: مقفولة لحد ما تفتحها من "
             "«الموديولات» («موقع العيادة»)، وأي عيادة عندها موقع تقدر تفتحها. "
             "(الإعدادات ← التشغيلية ← «إدارة موقعك»، للمدير): "
             "اكتب النبذة ومواعيد العمل والخدمات والمقالات بالعربي والإنجليزي، "
             "وروابط الفيديوهات (يوتيوب / تيك توك / فيسبوك بس)، وصور العيادة — "
             "الصورة اللي فيها طفل ما تتحفظش غير لما تعلّم إن الأهل وافقوا "
             "كتابة. آراء الأهل بتظهر هنا لو وافقوا وهم بيقيّموا، وما تطلعش على "
             "الموقع غير لما تدوس «اعرضه»، وبالاسم الأول اللي كتبوه بس، واسم "
             "الطفل وأي تاريخ أو تليفون بيتشالوا من النص. «شوف قبل ما تنشر» "
             "بتوريك اللي هيطلع بالظبط، وزرار «انشر على الموقع» جوّاها. وطلبات "
             "الحجز من الموقع بتيجي طابور «طلبات المواعيد» بمصدر «الموقع». "
             "البرنامج هو اللي بيكلّم الموقع بمفتاح في clinic.env؛ مفيش حاجة "
             "على الإنترنت بتوصل للبرنامج.",
             "<b>Your website</b> — for a clinic that has a website of its own: "
             "off until you switch it on under «Modules» («Clinic website»); any "
             "clinic with a website can. (Settings → Operational → «Your website», "
             "for the administrator): write the about text, opening hours, "
             "services and articles in Arabic and English, video links "
             "(YouTube / TikTok / Facebook only) and clinic photos — a photo "
             "with a child is kept only once you tick that the parents agreed "
             "in writing. Parents' reviews appear here if they agreed when "
             "rating, and reach the website only once you press «Show», under "
             "the first name they typed, with the child's name and any date or "
             "phone taken out. «Preview before publishing» shows exactly what "
             "goes out, and «Publish to the website» is on it. Booking requests "
             "from the website arrive in «Appointment requests» marked "
             "«Website». The program calls the website with a key in "
             "clinic.env; nothing on the internet reaches the program."),
            ("<b>إدارة موقعك — الشكل والمواسم والمواعيد (٢٧ ديسمبر):</b> بابها في القائمة الجانبية "
             "للمدير لما الموقع مفتوح، وجنب الشاشة <b>معاينة حيّة</b> للموقع (كمبيوتر أو موبايل، عربي أو "
             "إنجليزي). تبويب <b>الشكل والقوالب</b>: قالب (شكل موقعك، ناعم، رسمي، مبهج للأطفال) وحركة "
             "وحواف ولون، والمعاينة بتتغير قبل ما تحفظ. تبويب <b>المواسم والتهاني</b>: اختار المناسبة "
             "فيتكتب لك كلام جاهز بالفصحى تعدّله، وحط من/لحد؛ التهنئة بتظهر فوق الموقع بحركتها في ميعادها "
             "بس وبعده بتختفي، و«شوفها» بتوريها في المعاينة قبل ميعادها. تبويب <b>مواعيد العمل</b>: علّم "
             "الأيام المفتوحة واكتب الساعات (وفترة تانية لو بتقفلوا الضهر)، و«زي السبت لكل الأيام» بيملا "
             "الباقي؛ الموقع بيعرض الجدول ويقول للأهل «مفتوح الآن» أو «مغلق الآن». كل ده بيوصل الموقع "
             "لما تدوس «انشر على الموقع».",
             "<b>Your website — look, seasons and hours (27 Dec):</b> its door is in the side menu for the "
             "administrator while the website is on, and beside the screen is a <b>live preview</b> of the "
             "website (desktop or phone, Arabic or English). <b>Look & templates</b>: a template (your site's "
             "style, soft, formal, playful), movement, corners and a colour — the preview changes before you "
             "save. <b>Seasons & greetings</b>: pick the occasion and ready words are written for you to "
             "edit, with from/to dates; the greeting shows on top of the website with its movement only "
             "between its dates and then disappears, and «See it» shows it in the preview before its dates. "
             "<b>Opening hours</b>: tick the open days and write the hours (and a second span for a clinic "
             "that closes at midday); «Saturday's for every day» fills the rest. The website shows the table "
             "and tells parents «Open now» or «Closed now». All of it reaches the website when you press "
             "«Publish to the website»."),
            ("<b>الحجز من الموقع بالمواعيد الفاضية بس:</b> في «إدارة موقعك» ← «مواعيد العمل» علّم "
             "«اعرض المواعيد الفاضية بس على الموقع» (مقفولة لحد ما تفتحها). لو العيادة بتحجز بالتوقيت "
             "(«ترتيب الكشف» في الإعدادات) الأهل بيشوفوا الأيام وبعدين الساعات الفاضية بس؛ ولو بالدور "
             "بيشوفوا الأيام وكام مكان فاضل في كل يوم، واليوم الكامل بيظهر مشطوب. ده محسوب من جداول "
             "عمل الأطباء والإجازات والمحجوز و«أقصى عدد مرضى» و«منهم أونلاين». البرنامج كل كام "
             "دقيقة بيسحب طلبات الموقع لـ«طلبات المواعيد» (بالساعة اللي الأهل اختاروها) ويبعت "
             "الفاضي من جديد، والموقع نفسه مش بيدّي نفس المكان لاتنين. الشاشة بتوريك أول ٧ أيام "
             "زي ما الأهل شايفينها.",
             "<b>Booking from the website with free places only:</b> under «Your website» → «Opening "
             "hours» tick «Show only the free places on the website» (off until you turn it on). When "
             "the clinic books by time («Queue order» in the settings) families see the days, then only "
             "the free times; by turn, they see the days and how many places are left on each, a full "
             "day crossed out. It is worked out from the doctors' schedules, their time off, what is "
             "booked, «Max patients» and «Of them online». Every few minutes the program brings the "
             "site's requests into «Booking requests» (with the time the family picked) and sends what "
             "is free again, and the site itself never gives one place to two families. The screen "
             "shows the first 7 days as families see them."),
            ("<b>موقع ليه زينة مناسبات خاصة بيه:</b> لو صفحات موقعك فيها زينتها هي (زي موقع GROWELL: "
             "فانوس رمضان وبلالين العيد وتلج رأس السنة)، المواسم اللي في البرنامج بتتحكم في "
             "<b>مدة الظهور</b> بس — من إمتى لإمتى — والشكل والكلام بيفضلوا بتوع الموقع. رمضان "
             "والأعياد بيتحركوا كل سنة، فتعدّل التاريخ من «المواسم والتهاني» وتدوس «انشر على الموقع». "
             "مناسبة تقفلها أو تشيلها من البرنامج بتختفي من الموقع كمان. اللي بيفهمه الموقع: رمضان، "
             "عيد الفطر، عيد الأضحى، رأس السنة. ومرة واحدة بس، اللي بيعدّل صفحات الموقع يزوّد بعد سطر "
             "assets/occasions.js سطر بيقرا /occasions.js من عنوان الـ Worker.",
             "<b>A website with decorations of its own:</b> when your site's pages draw their own "
             "decorations (as GROWELL's do: a Ramadan lantern, Eid balloons, New Year snow), the program's "
             "seasons control <b>how long each one shows</b> — from when to when — and the look and the "
             "wording stay the site's. Ramadan and the Eids move every year: correct the dates under "
             "«Seasons & greetings» and press «Publish to the website». A season switched off or removed "
             "in the program stops on the site too. The site understands Ramadan, Eid al-Fitr, Eid al-Adha "
             "and New Year. Once only, whoever edits the site's pages adds, after the assets/occasions.js "
             "line, a line that loads /occasions.js from the Worker's address."),
            ("<b>هات مواعيد الطبيب من البرنامج:</b> في «إدارة موقعك» ← «مواعيد العمل» الزرار ده بيملا "
             "الجدول من «المواعيد» ← «جداول عمل الأطباء» — كل الدكاترة الشغالين، والفترات اللي بتلمس "
             "بعض بتبقى فترة واحدة، ومن غير مواعيد رمضان — علشان ماتكتبش المواعيد مرتين. بيملا بس: "
             "راجع واضغط «احفظ المواعيد». والعنوان على الموقع بييجي لوحده من بيانات العيادة في "
             "الإعدادات.",
             "<b>Get the doctor's hours from the program:</b> under «Your website» → «Opening hours» this "
             "button fills the table from «Appointments» → «Doctor schedules» — every working doctor, spans "
             "that touch joined into one, Ramadan windows left out — so the hours are not typed twice. It "
             "only fills: check and press «Save the hours». The address on the website already comes from "
             "the clinic's details in the settings."),
            ("<b>مواعيد العيادة والعنوان في مكان واحد (٢٨ ديسمبر):</b> «الإعدادات» ← «مواعيد العيادة والعنوان» "
             "(أو الزرار تحت العنوان في بيانات العيادة). جدول يوم بيوم بفترتين، و«هات مواعيد الطبيب من البرنامج»، "
             "والعنوان عربي وإنجليزي. اللي تحفظه هنا هو نفس جدول الموقع، وصفحة الأهل بتاخده على طول بدل سطورها، "
             "والموقع بيعرضه بعد «انشر». ولو علّمت «رد الواتساب يمشي على نفس المواعيد» الرد الأوتوماتيك «إحنا خارج "
             "المواعيد» بياخد من أول ما تفتح لآخر ما تقفل كل يوم. الشاشة بتقول فوق هيظهر فين، وتحت بتوري الأهل "
             "هيقروه إزاي.",
             "<b>Clinic hours and address in one place (28 Dec):</b> Settings → «Clinic hours and address» "
             "(or the button under the address in the clinic's details). A day-by-day table with two spans, "
             "«Get the doctor's hours from the program», and the address in Arabic and English. What you save "
             "is the website's own table; the parents' page takes it straight away in place of its own lines, "
             "and the website shows it after «Publish». Tick «The WhatsApp reply follows these hours» and the "
             "automatic «we're closed now» reply runs from each day's first opening to its last closing. The "
             "screen says at the top where it shows, and below how families will read it."),
            ("<b>المقالات على موقعك (٢٧ ديسمبر):</b> في «إدارة موقعك» ← «المحتوى» ← «المقالات» دوس "
             "«زوّد مقال»: اكتب العنوان والكلام (عربي وإنجليزي)، واختار <b>صورة للمقال</b> لو حابب. "
             "تحت الخانات بيظهر <b>شكل المقال على موقعك</b> وهو بيتكتب — بالصورة والتاريخ وعلامة "
             "«جديد» — وتقدر تقلّبه عربي/إنجليزي قبل ما تزوّده. لو فيه صورة لازم تعلّم إنها مفيهاش طفل "
             "أو إن أهله وافقوا كتابة. على الموقع الأحدث بيبقى فوق، ومكتوب عليه «جديد» أول ١٤ يوم. "
             "وبعد ما تزوّده دوس «انشر على الموقع».",
             "<b>Articles on your website (27 Dec):</b> in «Your website» → «Content» → «Articles» press "
             "«Add an article»: write the title and the text (Arabic and English) and choose <b>a picture</b> "
             "if you like. Under the boxes, <b>the article as your website will show it</b> appears as you "
             "type — with its picture, date and «New» mark — and you can switch it Arabic/English before "
             "adding it. With a picture, tick that there is no child in it or that the family agreed in "
             "writing. On the website the newest is first and marked «New» for its first 14 days. After "
             "adding it, press «Publish to the website»."),
            ("<b>سطر البرنامج وحقوق الملكية على موقعك وصفحة الأهل (٢٧ ديسمبر):</b> في آخر موقعك وآخر "
             "صفحة الأهل بيظهر «برنامج PediaPro · تطوير Eng. Mohamed Khafaga» وتحته نفس سطر حقوق الملكية "
             "اللي في البرنامج (القانون المصري رقم 82 لسنة 2002)، بالعربي أو الإنجليزي حسب لغة الصفحة. لو "
             "عايزه في مكان معيّن في موقعك حط فيه <code>&lt;div data-pp-credit&gt;&lt;/div&gt;</code>، وإلا بيتحط في آخر "
             "الصفحة. صفحة الأهل محتاجة Worker نسخة pp-19.",
             "<b>The program's line and the rights on your website and the parents' page (27 Dec):</b> at the "
             "foot of your website and of the parents' page shows «PediaPro · Developed by Eng. Mohamed "
             "Khafaga» with the program's own rights line under it (Egyptian Law No. 82 of 2002), in Arabic or "
             "English with the page. To place it somewhere in your website, put "
             "<code>&lt;div data-pp-credit&gt;&lt;/div&gt;</code> there; otherwise it goes at the end of the page. "
             "The parents' page needs Worker version pp-19."),
            ("<b>لينكات الحملات</b>: لكل بوست أو إعلان لينك بعلامة مصدر (ومعاه "
             "دكتور لو حبيت)، عشان تقرير العملاء المحتملين يقولك أنهي حملة "
             "جابت حجوزات.",
             "<b>Campaign links</b>: one link per post or ad, with a source "
             "tag (and a doctor if you like), so the leads report says which "
             "campaign brought bookings."),
        ],
    },
    {
        "key": "users",
        "module": "users",
        "icon": "person-gear",
        "title": ("المستخدمون والصلاحيات", "Users & permissions"),
        "lines": [
            ("<b>المستخدمون</b>: إضافة وتعديل وتعطيل، وربط المستخدم بطبيب.",
             "<b>Users</b>: add, edit, disable, and link a user to a doctor."),
            ("<b>الأدوار</b>: عدّل الأقسام المتاحة لكل دور، أو أنشئ دور جديد "
             "بالكامل من الشاشة — من غير تعديل ملفات.",
             "<b>Roles</b>: edit which sections each role reaches, or create a "
             "whole new role from the screen — no file editing."),
            ("<b>الأطباء</b>: التخصص واللقب والتوقيع والختم وسعر الكشف "
             "والنسب.",
             "<b>Doctors</b>: specialty, title, signature, stamp, consultation "
             "fee and shares."),
            ("<b>موافقة الطبيب على طلبات الحجز</b>: على صفحة الطبيب المدير "
             "يقدر يخلّيه على قاعدة العيادة، أو «الاستقبال لوحده»، أو "
             "«الاستقبال وبعده الدكتور».",
             "<b>A doctor's approval of booking requests</b>: on the doctor's "
             "page the admin can leave them on the clinic's rule, or set "
             "\"Reception alone\" or \"Reception, then the doctor\"."),
            ("<b>سجل التدقيق</b>: مين عمل إيه وإمتى ومن أي جهاز.",
             "<b>Audit log</b>: who did what, when, and from which device."),
            ("<b>تغيير الصلاحيات في السجل</b>: تعديل دور مستخدم أو تعطيله أو "
             "تحويله لمدير، وتعديل أقسام أو صلاحيات دور، بيتسجّل بالقيمة القديمة "
             "والجديدة (مثلاً «role: reception → doctor» أو «modules: +finance»). "
             "تغيير كلمة المرور بيتسجّل إنه حصل ومين عمله، من غير كلمة المرور نفسها.",
             "<b>Access changes in the log</b>: changing a user's role, "
             "switching them off or making them an administrator, and "
             "changing a role's sections or capabilities, are written with "
             "the old and the new value (e.g. «role: reception → doctor» or "
             "«modules: +finance»). A password change is written as having "
             "happened and by whom, never the password itself."),
            ("<b>قفل الجهاز</b>: ٥ كلمات مرور غلط من نفس الجهاز في ٥ دقايق — "
             "مهما كان اسم المستخدم — بتقفل الجهاز ده ربع ساعة، والرسالة "
             "بتقول فاضل كام دقيقة. ده غير قفل اسم المستخدم. الأرقام من "
             "الإعدادات ← سياسات التشغيل ← أمان تسجيل الدخول.",
             "<b>Device lock</b>: 5 wrong passwords from the same device "
             "within 5 minutes — whatever the username — lock that device for "
             "15 minutes, and the message says how many minutes are left. "
             "This is besides the username lock. The numbers are in Settings "
             "→ Workflow policies → Login security."),
            ("<b>طول كلمة المرور</b>: ٨ حروف على الأقل لما كلمة المرور تتعمل "
             "أو تتغيّر (من شاشة المستخدم أو من «حسابي»). العيادة تقدر تطلب أكتر "
             "من الإعدادات، مش أقل. الحسابات القديمة بتدخل عادي لحد ما كلمة "
             "مرورها تتغيّر.",
             "<b>Password length</b>: at least 8 characters when a password "
             "is set or changed (on the user screen or in «My profile»). The "
             "clinic can ask for more in Settings, never less. Older accounts "
             "still sign in until their password is next changed."),
            ("<b>مالك البرنامج 👑</b>: المالك متسجّل في ملف <code>owner.lock</code> "
             "على جهاز السيرفر جنب قاعدة البيانات، ومفيش شاشة بتغيّره، واستعادة "
             "نسخة قديمة ما بتغيّروش. حذف مستخدم، وعمل مدير جديد أو ترقية حد "
             "لمدير، وتعديل مدير تاني — للمالك بس. محدش يغيّر دوره أو يوقف "
             "حسابه بنفسه، ودور المالك وحالته محدش يغيّرهم ولا هو نفسه. اللي "
             "ليه سجلات بيتوقف بدل ما يتحذف. نقل الملكية بيتعمل على جهاز "
             "السيرفر بالأمر <code>flask set-owner اسم_المستخدم</code>، ولو "
             "الملف اتغيّر من برّه الجرس بيرن عند كل المديرين.",
             "<b>Program owner 👑</b>: the owner is written in an "
             "<code>owner.lock</code> file on the server machine beside the "
             "database; no screen changes it, and restoring an old backup does "
             "not either. Deleting a user, making or promoting an administrator, "
             "and editing another administrator are the owner's alone. Nobody "
             "changes their own role or switches their own account off, and the "
             "owner's role and status are nobody's to change — the owner "
             "included. Anyone with records is switched off instead of deleted. "
             "Ownership is moved on the server machine with "
             "<code>flask set-owner USERNAME</code>, and a file changed from "
             "outside rings the bell for every administrator."),
            ("<b>التحقق بخطوتين 🔐</b>: بعد كلمة المرور بيتكتب كود من ٦ أرقام من "
             "تطبيق Google Authenticator أو Microsoft Authenticator على الموبايل، "
             "بيتغيّر كل ٣٠ ثانية. بيتفعّل من «حسابي» ← «الأمان والتحقق بخطوتين»: "
             "اختار التطبيق، امسح الكود، اكتب أول رقم، واطبع ٨ أكواد طوارئ (كل واحد "
             "بيشتغل مرة لو الموبايل مش معاك). العيادة بتختار مين لازم يفعّله من "
             "الإعدادات ← سياسات التشغيل ← أمان تسجيل الدخول (من الأول: المالك "
             "والمديرين والأطباء)، و«بعدين» مسموحة ٣ مرات وبعدها شاشة التفعيل بس. "
             "اللي ضاع موبايله المالك بيصفّر الكود بتاعه من قايمة المستخدمين. ولو "
             "المالك نفسه ضاع موبايله وأكواده: ملف <code>disable_2fa.txt</code> "
             "جنب قاعدة البيانات على جهاز السيرفر بيوقف الكود للكل طول ما هو موجود، "
             "والجرس بيفضل أحمر. في شاشة الكود: أول ما يتكتب الرقم السادس الكود "
             "بيتبعت لوحده (ولصق الكود كله بيشتغل)، والخانات بتتحول لنقط وهو بيتأكد؛ "
             "لو صح تظهر علامة ✓ والبرنامج يفتح، ولو غلط الخانات تحمرّ وتفضى للكود "
             "الجاي. الدايرة اللي تحت بتقول فاضل كام ثانية قبل ما الكود يتغير. "
             "وفي شاشة الدخول نفسها: زرار «دخول» بيتقفل دايرة وهو بيتأكد؛ لو صح "
             "موجة بلون العيادة بتاخدك للشاشة الرئيسية، ولو غلط الزرار بيرجع ويهتز "
             "والسبب بيتكتب فوق الفورم.",
             "<b>Two-step sign-in 🔐</b>: after the password, a 6-digit code from "
             "Google Authenticator or Microsoft Authenticator on the phone, new "
             "every 30 seconds. Turned on from «My profile» → «Security and "
             "two-step sign-in»: choose the app, scan the code, type the first "
             "number, and print 8 emergency codes (each signs in once when the "
             "phone is not with you). The clinic chooses who must use it in "
             "Settings → Workflow policies → Login security (out of the box: the "
             "owner, administrators and doctors); «Later» is allowed 3 times, then "
             "only the setup screen opens. For someone who lost their phone, the "
             "owner clears their code from the users list. If the owner lost both "
             "phone and codes: a <code>disable_2fa.txt</code> file beside the "
             "database on the server machine switches the code off for everyone "
             "while it is there, and the bell stays red. On the code screen the code goes by itself once the sixth digit is typed (pasting the whole code works too), and the boxes turn into dots while it is checked; right, a tick shows and the program opens; wrong, the boxes turn red and empty for the next code. The small circle below says how many seconds are left before the code changes. On the sign-in screen itself, the «Sign in» button folds into a circle while it checks; right, a wave in the clinic's colour takes you to the home screen; wrong, the button comes back with a shake and the reason shows above the form."),
            ("<b>كلمة المرور المؤقتة 🔑</b>: كلمة المرور اللي المدير بيعملها لحد "
             "(مستخدم جديد أو نسي كلمته) بتبقى مؤقتة: أول ما يدخل بيختار واحدة "
             "جديدة، ومينفعش تبقى زي المؤقتة، ومفيش شاشة تانية بتفتح قبلها.",
             "<b>Temporary password 🔑</b>: a password an administrator sets for "
             "someone (a new user, or one who forgot theirs) is temporary: at the "
             "first sign-in they choose a new one, which cannot be the same, and "
             "no other screen opens before it."),
            ("<b>الأجهزة الداخلة دلوقتي 💻</b>: من قايمة المستخدمين ← «الأجهزة الداخلة "
             "دلوقتي»: كل جهاز داخل بحساب، بالمتصفح والعنوان وإمتى دخل وآخر حركة. "
             "«اطرده» بيقفل جهاز واحد، و«اطرد كل أجهزته» لشخص، و«اطرد الكل» لكل "
             "اللي تقدر تقفله ماعدا جهازك. أجهزة مدير تاني بيقفلها المالك بس. "
             "الجهاز بيتقفل من السيرفر بعد ٦٠ دقيقة من غير حركة (الشاشات اللي بتحدّث "
             "نفسها زي الجرس مش حركة). و«الحساب العادي يدخل من جهاز واحد» مقفولة من "
             "الأول؛ لو العيادة فتحتها، دخوله من جهاز تاني بيقفل الأول، والمديرين مش "
             "داخلين في ده. الاتنين بيتغيّروا من "
             "الإعدادات ← سياسات التشغيل ← أمان تسجيل الدخول. وتغيير الباسورد أو "
             "الدور أو إيقاف الحساب بيقفل كل أجهزة الشخص (باسوردك إنت بتقفل أجهزتك "
             "التانية بس). والجهاز اللي اتقفل بيقول السبب في شاشة الدخول، حتى لو "
             "كان معلّم «افتكرني».",
             "<b>Devices signed in now 💻</b>: from the users list → «Devices "
             "signed in now»: every device signed in to an account, with the "
             "browser, the address, when it signed in and its last activity. "
             "«Sign out» ends one device, «Sign out all their devices» one person, "
             "and «Sign out everyone» everything you may end except your own. "
             "Another administrator's devices are the owner's alone to end. The "
             "server signs a device out after 60 minutes with no activity (screens "
             "that refresh themselves, like the bell, are not activity). «An ordinary "
             "account signs in on one device only» is off out of the box; where "
             "the clinic turns it on, signing in on another device ends the first, "
             "and administrators are not included. Both change in "
             "Settings → Workflow policies → Login security. A new password, a "
             "new role or a switched-off account signs every device of the person "
             "out (your own new password, only your other devices). A device that "
             "was signed out says why on the sign-in page, even with «Remember "
             "me» ticked."),
            ("<b>سجل الدخول 🔑</b>: من «سجل الأمان والنشاط» ← «سجل الدخول»: كل "
             "دخول ومحاولة، بالمتصفح والعنوان. الدخول من متصفح عمر الشخص ما دخل "
             "منه بيتعلّم «جهاز جديد»، والدخول برّه مواعيد العيادة بيتعلّم «برّه "
             "المواعيد» (المواعيد بتتكتب في الإعدادات ← أمان تسجيل الدخول، "
             "وفاضية يعني مفيش). وكل علامة ليها زرار يعرضها لوحدها، و«فشل أو "
             "اتقفل» بيعرض الباسورد الغلط والكود الغلط والقفل المؤقت. وفيه فلتر "
             "بالشخص والتاريخ (أيام العيادة). والجرس بينبّه المديرين لما اسم ياخد "
             "٣ باسوردات غلط في ربع ساعة، أو جهاز يتقفل من كتر المحاولات، أو حد "
             "يدخل من جهاز جديد أو برّه المواعيد؛ والتنبيه بيفتح السجل على اللي "
             "حصل، وكل واحد بيتقفل من نفس مكان المواعيد في الإعدادات.",
             "<b>The sign-in log 🔑</b>: from «Security & activity log» → «Sign-in "
             "log»: every sign-in and every try, with the browser and the address. "
             "A sign-in from a browser the person never used before is marked «New "
             "device», and one outside the clinic's hours «After hours» (the hours "
             "are set in Settings → Login security; empty means none). Each mark "
             "has a button that shows it alone, and «Failed or locked» shows wrong "
             "passwords, wrong codes and the temporary locks. Filter by person and "
             "by date (the clinic's days). The bell tells the administrators when "
             "a name takes 3 wrong passwords in a quarter of an hour, a device is "
             "locked for too many tries, or somebody signs in from a new device "
             "or after hours; the alert opens the log on what happened, and each "
             "is switched off where the hours are set."),
            ("<b>سجل تعديل وحذف السجلات الطبية 🩺</b> (للمدير): من «سجل الأمان والنشاط» "
             "← «تعديل وحذف السجلات الطبية». أي تعديل في ملف مريض أو زيارة أو تشخيص أو "
             "روشتة أو تطعيم أو قياس أو تحليل أو مرفق بيتسجل لوحده: مين وإمتى، وكل خانة "
             "اتغيّرت قبل وبعد. وأي حذف بيتسجل بكل بيانات السجل واللي اتمسح معاه (زي أدوية "
             "الروشتة)، وزرار «رجّعه» بيرجّعه زي ما كان بنفس رقمه. ولو السجل تابع لحاجة "
             "اتمسحت (تشخيص زيارته اتمسحت) رجّع الأصل الأول. الملف المرفق بيفضل على الجهاز "
             "بعد الحذف علشان يرجع كامل. السجل ده بيتضاف ليه بس: محدش يقدر يعدّل فيه أو "
             "يمسح منه. وفيه زراير «تعديل» و«حذف» و«اترجع».",
             "<b>Medical record edits and deletions 🩺</b> (administrators): from «Security & "
             "activity log» → «Medical record edits and deletions». Every change to a "
             "patient's file, a visit, a diagnosis, a prescription, a vaccine, a measurement, "
             "a lab or imaging result or an attachment is recorded on its own: who, when, "
             "and each changed field before and after. Every deletion keeps the whole "
             "record and what went with it (a prescription's medicines), and «Restore» "
             "brings it back as it was, with the same number. If it belongs to something "
             "that was deleted too (a diagnosis whose visit is gone), restore that first. "
             "An attached file stays on the computer after it is deleted, so it comes back "
             "whole. Rows are only ever added: nobody can change or remove one. Buttons "
             "show «Edited», «Deleted» and «Restored» alone."),
            ("<b>دخول المطوّر</b> (لصاحب المنشأة): حساب المبرمج ما بيدخلش "
             "غير لما إنت تفتح له الباب — لمدة إنت بتحددها وبسبب إنت بتكتبه. "
             "جوّه المدة معاه صلاحياتك، ما عدا حسابات الموظفين ومسح البيانات "
             "واسترجاع نسخة والترخيص والباب نفسه. وكل صفحة وكل حفظ بيتسجّل، "
             "ولما المدة تخلص بيخرج مع أول ضغطة.",
             "<b>Developer access</b> (for the owner): the developer's account "
             "signs in only when you open the door — for a time you choose, "
             "for a reason you write. Inside, it holds your powers, except "
             "staff accounts, wiping data, restoring a backup, the licence and "
             "the door itself. Every page and every save is recorded, and "
             "when the time is up it is signed out on its next click."),
        ],
    },
    {
        # RCA_PLAN.md — the quality team's (whoever reviews the incident
        # reports); a department's head reaches the same screen for their own.
        "key": "rca",
        "capability": "incident_manage",
        "icon": "diagram-2",
        "title": ("تحليل الأسباب (عظم السمكة وباريتو)", "Cause analysis (fishbone and Pareto)"),
        "lines": [
            ("<b>المشكلة</b> (الجودة ← تحليل الأسباب ← «مشكلة جديدة»): مؤشر جودة بعيد "
             "عن هدفه (الشاشة بتعرض المؤشرات البعيدة عن هدفها ومحدش بيحللها، بزرار "
             "«حلّل»)، أو الشكاوى، أو الحوادث، أو مشكلة تكتبها بإيدك — للمستشفى كلها "
             "أو لقسم.",
             "<b>The problem</b> (Quality → Cause analysis → «New problem»): a "
             "quality measure off its target (the screen lists those nobody is "
             "analysing, with «analyse»), the complaints, the incidents, or one "
             "you write — for the whole hospital or for one department."),
            ("<b>الأسباب</b>: كل سبب على فئة (الناس، الإجراءات، التواصل، الأجهزة، "
             "المكان، السياسة، ظروف المريض) ووزن = حصل كام مرة. في الشكاوى والحوادث "
             "الأسباب «من النظام» محسوبة لوحدها: الشكوى بسببها الجذري وموضوعها، "
             "والحادثة بالفئة اللي المراجِع بيختارها في مراجعتها ونوعها. وتقدر "
             "تضيف عليهم بإيدك.",
             "<b>The causes</b>: each on a category (people, process, "
             "communication, equipment, environment, policy, patient factors) "
             "with a weight — how many times it happened. For complaints and "
             "incidents the causes «from the system» are counted: a complaint by "
             "its root cause and subject, an incident by the category its "
             "reviewer chooses and its kind. You can add to them by hand."),
            ("<b>رسمتين من نفس القايمة</b>: باريتو بالأتقل الأول وخط الـ٨٠٪ — "
             "والجملة فوق بتقول أكبر سبب وأول كام سبب بيعملوا ٨٠٪، فابدأ بيهم — "
             "وعظم السمكة بأتقل ٣ أسباب في كل فئة. اختار شهر أو ربع أو سنة، و«الكل / "
             "من النظام / يدوي».",
             "<b>Two drawings of one list</b>: the Pareto heaviest first with "
             "the 80% line — the sentence above names the biggest cause and how "
             "many make 80%, start with those — and the fishbone with the three "
             "heaviest causes on each category. Pick a month, a quarter or a "
             "year, and «All / From the system / Manual»."),
            ("<b>من السبب لمشروع تحسين</b>: «ابدأ مشروع تحسين» على السبب، واكتب "
             "الهدف — المشروع بيظهر في «مشاريع التحسين» مربوط بالمؤشر. ومشكلة "
             "المؤشر بتحفظ قيمته يوم ما اتفتحت، والشاشة بتقول اتحسّن ولا اتسوأ.",
             "<b>From a cause to an improvement project</b>: «Start an "
             "improvement project» on the cause and write the aim — it appears "
             "under «Improvement projects», tied to the measure. A measure's "
             "problem keeps its value from the day it opened, and the screen "
             "says whether it got better or worse."),
            ("<b>رئيس القسم</b> (الحسابات ← مراكز التكلفة ← «رئيس القسم»): بيشوف "
             "الشاشة دي لمشاكل قسمه بس، وبيفتح مشاكل لقسمه بس.",
             "<b>The department head</b> (Finance → Cost centres → «Department "
             "head»): sees this screen for their own department's problems only, "
             "and opens problems for it only."),
        ],
    },
    {
        "key": "settings",
        "module": "settings",
        "icon": "gear",
        "title": ("الإعدادات وأدوات البيانات", "Settings & data tools"),
        "lines": [
            ("<b>🔄 أعد تشغيل السيرفر (٢٨ ديسمبر):</b> من الإعدادات ← «التحديث والإصدار»، للمدير. البرنامج بيقف "
             "ثواني على كل الأجهزة وبيرجع لوحده، وبيطلع شباك بيعدّ الثواني لحد ما السيرفر يرجع، ويقول «رجع في ١٤ "
             "ثانية» ويرجّعك للبرنامج (وبيرن رنّة خفيفة). المرة الجاية العدّ بيبدأ من الوقت اللي أخده آخر مرة. الزرار بيظهر "
             "بس لما البرنامج شغال كخدمة (service.bat)؛ لو متشغّل بالإيد (start.bat) بيقولك ليه مش موجود. "
             "<b>ونفس الشباك بعد «اقفل البرنامج وحدّث»</b>: بيعدّ وهو التحديث شغال، ولما البرنامج يرجع بالإصدار الجديد بيقول "
             "«تم التحديث بنجاح» ورقم الإصدار والوقت. لو رجع على نفس الإصدار القديم بيقولك إن التحديث ماكملش.",
             "<b>🔄 Restart the server (28 December):</b> Settings → «Update & version», for the admin. The program stops "
             "for a few seconds on every device and comes back by itself; a window counts the seconds until the server "
             "answers, says «Back in 14 seconds» and takes you back (with a soft chime). Next time the count starts from "
             "how long the last one took. The button shows only when the program runs as a service (service.bat); "
             "started by hand (start.bat) it says why it is not there. <b>The same window after «Close the program and "
             "update»</b>: it counts while the update runs and, once the new version answers, says «Updated "
             "successfully» with the version and the time. If it came back on the same old version it says the update "
             "did not finish."),
            ("<b>🎁 نقاط الولاء (٢٦ ديسمبر):</b> من الإعدادات ← «نقاط الولاء»، للمدير. <b>مقفولة لحد ما تشغّلها</b>. "
             "الأهل بيجمعوا نقاط من الفلوس اللي دفعوها فعلاً على فواتير أطفالهم (ناقص اللي اترجع)، ومن الجرعات "
             "اللي اتسجّلت إنها اتدّت في العيادة (مش برّه). النقاط للعيلة كلها لو الطفل في عيلة، وإلا للطفل لوحده. "
             "بتحدد كل كام جنيه بكام نقطة، وكام نقطة للجرعة، والنقطة صالحة كام يوم (من ٣٠ لـ ١٠٩٥). "
             "والمكافآت: النوع (شهادة، خصم بمبلغ، خدمة مجانية، هدية)، والأيقونة، والاسم بالعربي والإنجليزي، "
             "والنقاط، والقيمة، وأقصى عدد مرات، وتاريخ من ولحد، والترتيب. المكافأة اللي اتاخدت قبل كده مابتتمسحش: بتتوقف بس. "
             "و«اعرض النقاط للأهل» بيحط كارت النقاط في صفحتهم. كل تغيير بيتسجّل في سجل النشاط. "
             "<b>وفي ملف الطفل</b> ← تبويب الحسابات، كارت «🎁 نقاط الطفل» أو «نقاط العيلة» (وأسماء الإخوات): الرصيد، "
             "وجاي منين (مدفوع آخر كام يوم، وكام جرعة)، واللي هيخلص قريب، والمكافآت. اللي بياخد فلوس بيدوس «استبدال» "
             "ويكتب ملاحظة لو عايز، والبرنامج بيقوله يعمل إيه (يطبّق الخصم، أو يطلّع الشهادة، أو يسلّم الهدية). "
             "وسجل آخر ٢٠ استبدال، والمدير بس اللي يلغي استبدال وترجع النقاط. "
             "<b>ومكافأة «خصم بمبلغ» بتتاخد من شاشة التحصيل</b>، على الفاتورة نفسها: تحت الخصم فيه «استبدال نقاط على الفاتورة دي» "
             "بالرصيد والمكافآت اللي الرصيد يكفيها، تختار واحدة فينزل خصمها من الإجمالي قبل ما تحصّل. الاستبدال بيتسجّل على الفاتورة، "
             "ونصيب الدكتور بيتحسب على السعر بعد الخصم. لو الفاتورة أقل من قيمة الخصم، مابيتخصمش ومابتتاخدش نقاط. "
             "والاستبدال اللي على فاتورة مابيتلغيش من الملف: لو الفاتورة اترجعت كلها، النقاط بترجع لوحدها. "
             "<b>و«تقرير نقاط الولاء»</b> (التقارير ← الفلوس، أو الزرار في إعدادات النقاط): النقاط اللي اتكسبت في الفترة "
             "(من الفلوس ومن التطعيمات)، واللي اتستبدلت وكام مرة، وقيمة الخصومات وكام منها على الفاتورة، واللي اتلغت أو رجعت. "
             "وتحتهم الرصيد اللي على العيادة النهارده: النقاط اللي في إيد الأهل جوه الصلاحية، وقيمتها لو كلها اتستبدلت على أحسن "
             "خصم شغال (في حدود كل مكافأة)، وأكبر ١٠ أرصدة بلينك لملف الطفل. "
             "<b>ونقاط الولاء على صفحة الأهل (٢٧ ديسمبر):</b> لما النقاط شغالة و«اعرض النقاط للأهل» متعلّمة، صفحة الطفل "
             "بيبان فيها سطر «🎁 نقاط الولاء» برصيدهم. لما يفتحوه بيلاقوا الرصيد كبير، وقيمته خصم لحد كام جنيه، والنقاط اللي "
             "هتنتهي خلال شهر ويومها، والمكافأة الجاية بشريط وفاضل كام نقطة، والمكافآت (اللي يقدروا ياخدوها بالأخضر)، "
             "و«إزاي جمعنا النقاط دي؟» (كل كام جنيه بكام نقطة، والجرعة بكام، والصلاحية، وكام من الفلوس وكام من التطعيمات "
             "وكام اتاخد). مفيش فيه فواتير ولا مبالغ اتدفعت. الصفحة مابتستبدلش حاجة: الاستبدال من الاستقبال زي ما هو. "
             "لو العيادة مش مشغّلة النقاط أو مش عارضاها للأهل، الصفحة زي ما هي. محتاج Worker نسخة pp-18.",
             "<b>🎁 Loyalty points (26 Dec):</b> Settings → «Loyalty points», for the admin. <b>Off until you turn it on</b>. "
             "Families earn points from what they actually paid on their children's bills (less refunds) and from doses "
             "recorded as given at the clinic (not outside). The points belong to the whole family when the child is in one, "
             "otherwise to the child. You set how many pounds make how many points, the points per dose, and how many days "
             "a point lasts (30 to 1095). Rewards: kind (certificate, money off, free service, gift), icon, Arabic and English "
             "name, points, value, most times, from/until dates, and order. A reward taken before cannot be deleted, only stopped. "
             "«Show the points to the parents» puts the points card on their page. Every change is logged. "
             "<b>On the child's file</b> → the money tab, a «🎁 Child's points» or «Family points» card (with the brothers' names): "
             "the balance, where it came from (paid in the last days, doses), what expires soon, and the rewards. Whoever takes "
             "money presses «Redeem», adds a note if wanted, and is told what to do (apply the discount, issue the certificate, "
             "hand over the gift). The last 20 redemptions are listed, and only the admin cancels one and gives the points back. "
             "<b>A «money off» reward is taken at the till</b>, on the bill itself: under the discount, «Use points on this bill» "
             "shows the balance and the rewards it can buy; pick one and its amount comes off the total before you collect. The "
             "redemption is written on the bill, and the doctor's share is worked out on the lower price. A bill smaller than the "
             "reward is refused and no points are used. A redemption on a bill is not undone from the file: when the whole bill "
             "is refunded, its points come back by themselves. "
             "<b>The «Loyalty points report»</b> (Reports → money, or the button on the points settings): points earned in the "
             "period (from money and from doses), points taken and how many times, what the discounts were worth and how much of "
             "it was on the bill, and those cancelled or returned. Under it, what the clinic owes today: the points families hold "
             "inside the validity, what they would cost if all of it went on the best discount on offer (within each reward's "
             "limit), and the ten largest balances with a link to the child's file. "
             "<b>Loyalty points on the parents' page (27 Dec):</b> when points are on and «Show the points to the parents» is "
             "ticked, the child's page has a «🎁 Loyalty points» line with the balance. Opened, it shows the balance large, what it "
             "is worth in money off, the points that expire within a month and the day, the next reward with a bar and how many "
             "points are left, the rewards (those within reach in green), and «How did we earn these points?» (how many pounds "
             "make a point, points per dose, how long a point lasts, and how many came from money, from vaccines, and were used). "
             "No bills and no amounts paid are on it. The page redeems nothing: redeeming stays at the front desk. A clinic that "
             "does not run points, or does not show them to families, sees its page as it was. Needs Worker version pp-18."),
            ("<b>تبويبات شاشة الإعدادات متجمّعة بأبوابها:</b> فوق الشاشة «الإعدادات "
             "الطبية» (إكلينيكي ونص الموافقة)، و«التشغيلية والإدارية» (العيادة "
             "والشعار والترقيم واللوحة والقوايم والسياسات والفاتورة الإلكترونية)، "
             "و«التقنية — البرنامج» (الذكاء الاصطناعي والتحديث). نفس الفورم ونفس "
             "الحفظ، واللينكات القديمة بتفتح نفس التبويب.",
             "<b>The settings tabs are grouped by door:</b> at the top, «medical» "
             "(clinical and the consent wording), «operational and administrative» "
             "(clinic, logo, numbering, board, lists, policies, e-invoice) and "
             "«technical — the program» (AI and updates). Same form, same save, and "
             "old links open the same tab."),
            ("<b>كل الإعدادات في أبوابها:</b> من الإعدادات ← «كل الإعدادات في أبوابها» "
             "صفحة فيها كل شاشة إعدادات في البرنامج متقسمة أربع أبواب: <b>الطبية</b> "
             "(الحدود وأرقام التنبيهات ودليل الأدوية والتطعيمات ونص الموافقة…)، "
             "و<b>التشغيلية والإدارية</b> (بيانات العيادة والترقيم والأسعار والمواعيد "
             "والموظفين…)، و<b>التقنية — الأجهزة</b> (الأجهزة الطبية وأجهزة المعمل)، "
             "و<b>التقنية — البرنامج</b> (التحديث والنسخ الاحتياطي والرخصة والربط). "
             "فوقها خانة بحث. كل كارت لينك للشاشة زي ما هي، ومكتوب عليه مين يفتحها؛ "
             "واللي مش مسموحله يفتحها بيشوفها رمادي وجنبها السبب. إعدادات الأقسام "
             "المقفولة (زي الأسرّة والعمليات والمعمل) ما بتظهرش.",
             "<b>All settings, by door:</b> Settings → «All settings, by door» is "
             "one page with every settings screen in the program in four doors: "
             "<b>medical</b> (limits, alert numbers, the drug guide, vaccines, the "
             "consent wording…), <b>operational and administrative</b> (clinic "
             "details, numbering, prices, bookings, staff…), <b>technical — "
             "devices</b> (medical devices and lab analysers) and <b>technical — "
             "the program</b> (update, backups, licence, links). A search box sits "
             "on top. Each card links to the screen as it is and says who opens "
             "it; a card you may not open shows grey with the reason. Settings of "
             "parts that are switched off (beds, theatres, the lab…) do not show."),
            ("<b>الإعدادات الطبية للمدير الطبي 🩺:</b> المدير يدّي المدير الطبي صلاحية "
             "«الإعدادات الطبية» من شاشة المستخدم ← «استثناءات المستخدم». بعدها بيلاقي "
             "«الإعدادات الطبية» في القايمة الجانبية: حدود التنبيهات ونص الموافقة "
             "في صفحة لوحدها، ومنها لينكات لأرقام تنبيهات اللوحات وقايمة G6PD ودليل "
             "الأدوية والتحاليل وجداول Fenton والاختصارات والمخاطر. ما بيشوفش إعدادات "
             "الفلوس ولا النسخ الاحتياطي ولا مفاتيح الذكاء الاصطناعي. أي حفظ بيغيّر "
             "رقم أو نص بيتكتب في سجل النشاط بالقيمة القديمة والجديدة. والمدير بيفتح "
             "كل ده زي ما كان.",
             "<b>Medical settings for the medical director 🩺:</b> the administrator "
             "grants the medical director «Medical settings» from the user's screen → "
             "«Exceptions for this user». They then find «Medical settings» in the side menu: "
             "the alert thresholds and the consent wording on a page of their own, "
             "with links to the panels' alert numbers, the G6PD list, the drug and "
             "test guides, the Fenton tables, the abbreviations and the risks. They do "
             "not see the money settings, the backups or the AI keys. Every save that "
             "changes a number or a text is written to the activity log with the old "
             "and new value. The administrator opens all of it as before."),
            ("<b>هوية المنشأة</b> والشعار والعملة، و<b>معالج أول تشغيل</b> "
             "بيجهّز التخصص والخدمات وأنواع الزيارات من أول مرة.",
             "<b>Facility identity</b>, logo and currency, plus a <b>first-run "
             "wizard</b> that sets up the specialty, services and visit types "
             "from the start."),
            ("<b>الشكاوى والجودة ومكافحة العدوى</b> بقوا في «تجهيز المنشأة» ← «الموديولز "
             "المفعّلة» زي أي موديول: الشكاوى شغالة من الأول وتقدر تقفلها، و«الجودة "
             "وسلامة المرضى» (الحوادث وتحليل الأسباب واللجان والأدلة) و«مكافحة العدوى» "
             "(ونظافة الأيدي) بتوع المستشفى: بيشتغلوا لوحدهم لما تختار عنبر أو عناية أو "
             "حضّانات أو طوارئ أو عمليات، والعيادة اللي من غير أسرّة ما بتشوفهمش. المقفول "
             "مالوش باب في القايمة ولا لينك ولا جرس.",
             "<b>Complaints, quality and infection control</b> are now in «Facility "
             "setup» → «Enabled modules» like any module: complaints are on from "
             "the start and can be switched off; «Quality & patient safety» "
             "(incidents, root causes, committees, guidelines) and «Infection "
             "control» (and hand hygiene) are a hospital's: they come on with a "
             "ward, ICU, NICU, emergency room or theatre, and a clinic without "
             "beds does not see them. What is off has no door, link or bell."),
            ("<b>شكل كارت المريض</b> (الإعدادات ← اللوجو): التصميم (الجديد بالموجات، "
             "الأصلي السادة، علامة ناعمة، ألوان الهوية، خطوط دقيقة، أو شريط جانبي)، "
             "الشعار في الخلفية (شعار البرنامج أو شعار العيادة أو من غير)، لونه وشفافيته "
             "ومكانه، والاختصارات (تحت «خيارات أخرى» أو كلها ظاهرة)، وشكل صورة الطفل — "
             "والكارت جنب الاختيارات بيتغيّر قدامك. بيتطبّق على الملف والكشف والطوارئ "
             "والإقامة والتطعيمات ومنحنى النمو؛ الحساسية والأمراض المزمنة جوّه الكارت "
             "بالأحمر والأصفر في كل الأشكال.",
             "<b>The patient card</b> (Settings → logo): the design (new with waves, "
             "original plain, soft mark, brand colours, fine-line stamp or side bar), "
             "the logo in the background (the program's, the clinic's or none), its "
             "colour, strength and place, the shortcuts (under «More options» or all "
             "shown) and the shape of the child's picture — with the card beside the "
             "choices changing as you go. It applies to the file, the visit, the "
             "emergency attendance, the stay, the vaccinations and the growth chart; "
             "the allergy and chronic illness stay inside the card in red and amber "
             "in every look."),
            ("<b>تفعيل/تعطيل الموديولات</b>: العيادة الصغيرة بتقفل اللي "
             "مش محتاجاه فيختفي من كل الشاشات.",
             "<b>Enable or disable modules</b>: a small clinic switches off "
             "what it does not need and it disappears from every screen."),
            ("<b>النسخ الاحتياطي</b>: نسخة يدوية، جدولة تلقائية، تنزيل، "
             "و<b>استعادة من داخل البرنامج</b> — مع نسخة أمان قبل أي استعادة.",
             "<b>Backups</b>: manual copies, a schedule, download, and "
             "<b>restore from inside the program</b> — with a safety copy "
             "taken before any restore."),
            ("<b>التحقق من النسخة</b>: كل نسخة بتتفحص لوحدها أول ما تتعمل — "
             "بتتفتح ويتقرا كل ملف جواها والصور كمان، ويتأكد إن قاعدة البيانات "
             "سليمة وبتاعة البرنامج ده — وجنبها «سليمة» أو «فيها مشكلة» "
             "والسبب، ولما تقف عليها بتقول فيها كام مريض وزيارة وفاتورة وملف. "
             "زرار «تحقق» بيفحص أي نسخة تاني في أي وقت (مثلاً بعد ما ترجّعها "
             "من فلاشة). لو آخر نسخة فيها مشكلة الجرس بيقول للمدير، "
             "والاسترجاع بيرفض النسخة اللي فيها مشكلة قبل ما يلمس الداتا.",
             "<b>Checking a backup</b>: every backup is checked on its own as "
             "soon as it is made — opened, every file in it read, photos "
             "included, and the database checked to be sound and to belong to "
             "this program — and shows «Sound» or «Has a problem» with the "
             "reason; hovering says how many patients, visits, invoices and "
             "files it holds. «Verify» checks any backup again at any time "
             "(for example after bringing it back from a flash drive). If "
             "the latest backup has a problem, the bell tells the "
             "administrator, and a restore refuses a backup with a problem "
             "before touching the data."),
            ("<b>طبقات الاحتفاظ</b>: فوق عدد النسخ لكل نوع، بيتحفظ أحدث نسخة "
             "قاعدة بيانات من كل يوم لمدة شهر ومن كل أسبوع لمدة ٣ شهور (العيادة "
             "بتغيّر الأرقام، والصفر بيقفل الطبقة). أحدث نسخة عمرها ما بتتمسح، "
             "والشاشة بتقول هيفضل كام نسخة وهيتمسح كام وحجمهم قبل ما تحفظ.",
             "<b>Retention layers</b>: on top of each kind's count, the newest "
             "database copy of each day is kept for a month and of each week "
             "for three months (the clinic changes the numbers; 0 switches a "
             "layer off). The newest copy is never deleted, and the screen says "
             "how many copies stay and go, and their size, before saving."),
            ("<b>نسخة يومية برّه الجهاز</b>: اختار فولدر على فلاشة أو جهاز تاني "
             "أو فولدر متزامن مع السحابة. كل ليلة أحدث نسخة سليمة ومشفّرة "
             "بتتنسخ فيه وتتراجع حرف بحرف، ونسخ البرنامج اللي عدّت ٣٠ يوم "
             "بتتشال منه. من غير باسورد النسخ مفيش نسخة بتطلع. لو عدّى يومين من "
             "غير نسخة الجرس بيقول للمدير.",
             "<b>Daily copy off this machine</b>: choose a folder on a flash "
             "drive, another computer or a cloud-synced folder. Each night the "
             "newest whole, encrypted copy goes there and is compared byte for "
             "byte, and the program's copies older than 30 days are removed. "
             "Without a backup passphrase nothing leaves. Two days without a "
             "copy and the bell tells the administrator."),
            ("<b>نسخة قبل العمليات الكبيرة</b>: قبل دمج ملفين لطفل واحد، وقبل "
             "استيراد قايمة مرضى أو تاريخ أو دليل أدوية، البرنامج بياخد نسخة "
             "ويتأكد إنها سليمة. لو النسخة فشلت العملية ما بتتعملش. "
             "والاستعادة بتطلب باسورد حسابك تاني.",
             "<b>A copy before big operations</b>: before merging two files of "
             "one child, and before importing a patient list, history or drug "
             "guide, the program takes a copy and checks it. If the copy fails "
             "the operation does not run. A restore asks for your account "
             "password again."),
            ("<b>اختبار الاستعادة الشهري</b>: مرة كل شهر أحدث نسخة سليمة "
             "بتتفتح زي الاستعادة على نسخة مؤقتة، مش على البيانات الشغالة، "
             "وتتفحص وأرقامها تتقارن باللي اتعدّ يوم ما اتاخدت، والنسخة اللي "
             "برّه الجهاز كمان. زرار «اختبر الاستعادة دلوقتي» في صفحة النسخ، "
             "ولو فشل أو اتأخر الجرس بيقول.",
             "<b>Monthly restore test</b>: once a month the newest whole copy "
             "is opened the way a restore opens it, on a temporary copy and "
             "never the live data, checked, and its counts compared with those "
             "taken the day it was made — the copy off this machine too. «Test a "
             "restore now» is on the backup page; if it fails or is overdue the "
             "bell says so."),
            ("<b>فولدر data بتاع العيادة</b>: قاعدة البيانات والصور والمستندات "
             "والنسخ الاحتياطية وملف clinic.env والترخيص كلهم في فولدر "
             "<code>data</code> جنب البرنامج. التحديث بيغيّر البرنامج وعمره ما "
             "بيلمس الفولدر ده، ولو هتنقل العيادة لجهاز تاني انقله كله. النسخة "
             "القديمة بتنقل حاجتها له لوحدها أول تشغيل بعد التحديث. وكل نسخة "
             "احتياطية بتقول قاعدة بياناتها واقفة عند أنهي خطوة ترقية، فالبرنامج "
             "الأقدم بيرفض نسخة من برنامج أحدث منه.",
             "<b>The clinic's data folder</b>: the database, photos and "
             "documents, backups, the clinic.env file and the licence all live "
             "in the <code>data</code> folder beside the program. An update "
             "replaces the program and never touches that folder; to move the "
             "clinic to another computer, move the whole folder. An older copy "
             "moves its files there by itself on the first start after the "
             "update. Every backup also records which upgrade step its "
             "database has reached, so an older program refuses a backup "
             "made by a newer one."),
            ("<b>فحص الفلوس بالقرش</b> (أدوات البيانات ← «فحص الفلوس بالقرش»): "
             "كل حساب فلوس في البرنامج بقى بالقرش، والتقريب نص لفوق (١٥٪ من "
             "٠٫٥٠ = ٠٫٠٨)، والمبلغ اللي فيه أكتر من رقمين بعد العلامة بيترفض بدل ما "
             "يتقرّب من غير ما حد يعرف. الشاشة بتدوّر على أي مبلغ متخزن بكسور زيادة "
             "من قبل، وبتتأكد إن القيود مقفولة ومفيش فاتورة متدفع فيها أكتر من "
             "قيمتها؛ و«قرّب للقرش» بياخد نسخة احتياطية قبل وبعد ويسجّل كل رقم اتغير. "
             "والحسابات اللي بالسالب (موظف أو أسرة هيتحاسبوا بعدين) بتتعرض بس وما "
             "بتتغيرش.",
             "<b>Money check to the piastre</b> (Data tools → «Money check to "
             "the piastre»): every money calculation is now done in piastres, "
             "rounded half up (15% of 0.50 = 0.08), and an amount typed with "
             "more than two places after the point is refused instead of being "
             "rounded unseen. The screen looks for any amount stored earlier with "
             "extra decimals, checks that journal entries balance and that no "
             "invoice took more than it came to; «Round to the piastre» takes a "
             "backup before and after and records every figure it changes. "
             "Accounts below zero (staff or a family who will settle later) are "
             "shown only, never changed."),
            ("<b>أنواع الزيارات</b> و<b>الأجهزة</b> وأدوات البيانات — "
             "و<b>منطقة الخطر</b> لمسح كل البيانات (بتتطلب كتابة DELETE).",
             "<b>Visit types</b>, <b>devices</b> and data tools — plus a "
             "<b>danger zone</b> that wipes everything (type DELETE)."),
            ("<b>البيانات التجريبية على الأقسام المفتوحة</b>: «تحميل البيانات "
             "التجريبية» بيحمّل للعيادة، ولكل قسم مفتوح نصيبه — العنابر "
             "والعلامات الحيوية والمعمل والصيدلية والعمليات والأسنان "
             "والنوبتجيات — والقسم المقفول ما بيتحمّلش له حاجة. قسم اتفتح "
             "بعدين؟ الزرار بيبقى «حمّل للأقسام اللي لسه مالهاش» وبيحمّل له "
             "هو بس.",
             "<b>Demo data for the sections you use</b>: \"Load demo data\" "
             "loads the clinic and gives each switched-on section its share "
             "— wards, vital signs, the lab, the pharmacy, theatres, "
             "dentistry and duty rosters — and nothing for a section that is "
             "off. Switched a section on later? The button becomes \"Load "
             "for the sections that have none yet\" and loads for that "
             "section only."),
            ("<b>امسح التجريبية بس</b>: بيشيل اللي التحميل عمله بالظبط، "
             "والحقيقي بيفضل مكانه؛ وصف تجريبي اتبنى عليه شغل حقيقي بيتساب "
             "ويتقال إنه اتساب. وبيانات تجريبية اتحمّلت في نسخة قديمة، قبل "
             "ما البرنامج يسجّل اللي بيحمّله؟ «دوّر على البيانات التجريبية "
             "القديمة» (لصاحب المنشأة) بيلاقيها من لحظة التحميل في سجل "
             "النشاط، <b>وبيعرض اللي لقاه قبل ما حاجة تتمسح</b>.",
             "<b>Remove the demo data only</b>: removes exactly what loading made, "
             "and the real data stays; a demo row that real work is built on "
             "is kept and reported. Demo data loaded by an older version, "
             "before the program recorded what it loads? \"Find the old demo "
             "data\" (for the owner) finds it from the moment it was loaded "
             "in the activity log, <b>and shows what it found before anything "
             "is removed</b>."),
            ("<b>مستشفى على جهاز واحد</b>: <code>WORKERS=4</code> في ملف "
             "<code>clinic.env</code> بيشغّل البرنامج على أربع عمليات بدل "
             "واحدة، فالأنوية كلها بتشتغل والشاشات ما بتبطّأش لما الناس "
             "تكتر. من غيره البرنامج شغّال زي ما هو. اتجرّب على لينكس؛ "
             "قبل ما مستشفى تعتمد عليه على ويندوز، الفني يعمل التجربة اللي "
             "في دليل التشغيل على أكتر من عملية.",
             "<b>A hospital on one machine</b>: <code>WORKERS=4</code> in "
             "<code>clinic.env</code> runs the program as four processes "
             "instead of one, so every core works and the screens stay quick "
             "as people are added. Without it the program runs exactly as "
             "before. Tested on Linux; before a hospital relies on it on "
             "Windows, the technician runs the check in the more-than-one-"
             "process guide."),
        ],
    },
]

# The capabilities, said in words a user recognises rather than in slugs.
CAPABILITY_LABELS = {
    "patient_medical": ("الاطلاع على الملف الطبي الكامل",
                        "View the full medical file"),
    "cashier": ("تحصيل المدفوعات وطباعة الإيصالات",
                "Collect payments and print receipts"),
    "service_change": ("تغيير الخدمة على الفاتورة، وإرجاع أو تحصيل الفرق",
                       "Change a service on a bill, and give back or collect "
                       "the difference"),
    "finance_manage": ("إدارة المالية بالكامل (الخدمات، الجهات، الدفاتر)",
                       "Full finance (services, payers, ledgers)"),
    "treasury_move": ("تحريك أموال العيادة بين الخزن",
                      "Move the clinic's money between tills"),
    "treasury_adjust": ("تسوية فروق الجرد (مدير فقط)",
                        "Write off counting differences (admin only)"),
    "medication_order": ("كتابة أوامر الدواء للأطفال المنوّمين",
                         "Write drug orders for admitted children"),
    "complaints_manage": ("متابعة الشكاوى والرد عليها وقفلها",
                          "Handle, answer and close complaints"),
    "incident_manage": ("مراجعة بلاغات الحوادث وتصنيفها والتحقيق فيها وقفلها",
                        "Classify, investigate and close incident reports"),
    "infection_control": ("مكافحة العدوى: تنبيه الميكروبات المنذرة والرد عليه، وتقارير نظافة الأيدي",
                          "Infection control: alert organisms and their answer, and hand-hygiene reports"),
    "antimicrobial_stewardship": ("ترشيد المضادات الحيوية: الموافقة على المقيّد والمراجعة بعد المزرعة",
                                  "Antimicrobial stewardship: restricted approvals and post-culture review"),
    "medical_settings": ("الإعدادات الطبية: حدود التنبيهات ونص الموافقة ودليل الأدوية والتحاليل",
                         "Medical settings: alert thresholds, consent wording, drug and test guides"),
}


def section_titles():
    """Every section's key and title — used by the services list on About."""
    return [(s["key"], s["title"]) for s in SECTIONS]


def visible_to(user, section, module_enabled=None):
    """Is this section about something ``user`` can actually reach?

    A section whose module is switched off for the whole facility is hidden
    from everybody, admin included: describing a screen that is not in the
    sidebar is how a guide starts lying.

    ``access="any"`` means module **or** capability, which is not a convenience
    — it is the rule ``cashier_access`` actually enforces on the till screens.
    A guide whose gate disagrees with the decorator is wrong in one of two
    directions, and both are worse than no guide.
    """
    module = section.get("module")
    capability = section.get("capability")
    if (module is not None and module_enabled is not None
            and not module_enabled(module)):
        return False
    if section.get("access") == "any":
        return ((module is not None and user.can_access(module))
                or (capability is not None and user.can(capability)))
    if module is not None and not user.can_access(module):
        return False
    if capability is not None and not user.can(capability):
        return False
    return True


def sections_for(user, module_enabled=None):
    """The sections this user's role can act on."""
    return [s for s in SECTIONS if visible_to(user, s, module_enabled)]


def modules_without_a_section():
    """Modules the guide says nothing about.

    The mirror of :func:`unknown_modules`, and the one that was missing.
    That function catches a section pointing at a module that does not exist;
    nothing caught a **module with no section**, so dentistry was added — a
    tooth chart, treatment plans, deposits — and the guide stayed silent about
    all of it. A dentist opened the handbook and found nothing about the
    screens they spend the day in.

    ``ALWAYS_ON`` members that are pure plumbing are not excused: `settings`
    and `users` both have sections, and `dashboard` does too.
    """
    covered = {s["module"] for s in SECTIONS if s.get("module")}
    return [m for m in MODULES if m not in covered]


def unknown_modules():
    """Sections pointing at a module that does not exist.

    A typo here silently hides a section from everybody — ``can_access`` says
    no to a module nobody has. Checked by a test rather than trusted.
    """
    known = set(MODULES)
    return [s["key"] for s in SECTIONS
            if s.get("module") is not None and s["module"] not in known]
