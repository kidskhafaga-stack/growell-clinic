# WhatsApp Cloud: the templates to submit to Meta

The program's automatic messages are *business-initiated*: Meta delivers free
text only to a family that wrote to the clinic in the last 24 hours. Every
other automatic message has to leave as a template Meta approved in advance
(`docs/plans/CONNECTHUB_PLAN.md` §13).

**How:** Meta Business Suite → WhatsApp Manager → Message templates → Create.
For each template below: the **name** exactly as written, the **category**
given, language **Arabic (ar)**, and the body copied as is (`{{1}}`, `{{2}}`…
are Meta's variables; use the sample values when Meta asks for examples).

**After approval:** in the program, Messages → «Connecting» (Cloud API):

1. paste the template's line into **Approved templates**
   (`name | ar | body`);
2. paste its link line into **Automatic messages on approved templates**
   (`type | name | variables`).

A type with no link keeps leaving as a plain message, which Meta delivers
only inside the 24 hours. A line with a mistake shows in red with the reason
and is not used.

Rules Meta applies, kept in every body here: a body never starts or ends with
a variable, two variables never sit side by side, and no variable carries a
line break (the program turns one into « — »).

---

## 1. Appointment confirmation — `growell_appt_confirm` · Utility

Body:

```
أهلاً، تم تأكيد موعد {{1}} في {{2}} يوم {{3}} الساعة {{4}} مع {{5}}. رقم الدور: {{6}}. نتمنى لكم الصحة والعافية.
```

Samples: سلمى أحمد · GROWELL Clinic · السبت ٣ يناير · ٥:٠٠ م · د. أحمد · 7

```
growell_appt_confirm | ar | أهلاً، تم تأكيد موعد {{1}} في {{2}} يوم {{3}} الساعة {{4}} مع {{5}}. رقم الدور: {{6}}. نتمنى لكم الصحة والعافية.
appointment_confirm | growell_appt_confirm | patient, clinic, date, time, doctor, queue
```

## 2. Appointment reminder — `growell_appt_reminder` · Utility

```
تذكير من {{1}}: عند {{2}} موعد يوم {{3}} الساعة {{4}} مع {{5}}. لو الموعد مش مناسب، برجاء إبلاغنا بالرد على الرسالة.
```

```
growell_appt_reminder | ar | تذكير من {{1}}: عند {{2}} موعد يوم {{3}} الساعة {{4}} مع {{5}}. لو الموعد مش مناسب، برجاء إبلاغنا بالرد على الرسالة.
appointment_reminder | growell_appt_reminder | clinic, patient, date, time, doctor
```

## 3. Survey after the visit — `growell_visit_survey` · Utility

```
أهلاً، شكراً إنكم زرتونا في {{1}} مع {{2}}. رأيكم في زيارة {{3}} بيفرق معانا، ومش هياخد غير دقيقة: {{4}} شكراً لوقتكم.
```

```
growell_visit_survey | ar | أهلاً، شكراً إنكم زرتونا في {{1}} مع {{2}}. رأيكم في زيارة {{3}} بيفرق معانا، ومش هياخد غير دقيقة: {{4}} شكراً لوقتكم.
feedback | growell_visit_survey | clinic, doctor, first_name, link
```

## 4. Birthday — `growell_birthday` · **Marketing**

```
كل سنة و{{1}} طيب! 🎉 عيلة {{2}} بتتمنالكم يوم سعيد وصحة دايمة. 🎂
```

```
growell_birthday | ar | كل سنة و{{1}} طيب! 🎉 عيلة {{2}} بتتمنالكم يوم سعيد وصحة دايمة. 🎂
birthday | growell_birthday | first_name, clinic
```

## 5. Vaccine due — `growell_vaccine_due` · Utility

```
تذكير من {{1}}: تطعيم {{2}} — {{3}} ({{4}}) مستحق بتاريخ {{5}}. برجاء الحجز في الموعد المناسب.
```

```
growell_vaccine_due | ar | تذكير من {{1}}: تطعيم {{2}} — {{3}} ({{4}}) مستحق بتاريخ {{5}}. برجاء الحجز في الموعد المناسب.
vaccine_due | growell_vaccine_due | clinic, patient, vaccine, dose, due_date
```

## 6. Vaccine given — `growell_vaccine_given` · Utility

```
تم بحمد الله تطعيم {{1}} — {{2}} ({{3}}). الجرعة القادمة بتاريخ {{4}}. مع تحيات {{5}}.
```

```
growell_vaccine_given | ar | تم بحمد الله تطعيم {{1}} — {{2}} ({{3}}). الجرعة القادمة بتاريخ {{4}}. مع تحيات {{5}}.
vaccine_given | growell_vaccine_given | patient, vaccine, dose, next_date, clinic
```

## 7. Follow-up the doctor asked for — `growell_followup_due` · Utility

```
تذكير من {{1}}: {{2}} طلب متابعة {{3}} يوم {{4}}. لو لسه ما حجزتوش، ردّوا على الرسالة وهنحجزلكم.
```

```
growell_followup_due | ar | تذكير من {{1}}: {{2}} طلب متابعة {{3}} يوم {{4}}. لو لسه ما حجزتوش، ردّوا على الرسالة وهنحجزلكم.
followup_due | growell_followup_due | clinic, doctor, patient, date
```

## 8. Missed appointment — `growell_no_show` · Utility

```
اطمنّا على {{1}} 🌱 ماشُفناكوش في موعد {{2}}. لو لسه محتاجين متابعة، ردّوا على الرسالة وهنحجزلكم في أقرب وقت مناسب.
```

```
growell_no_show | ar | اطمنّا على {{1}} 🌱 ماشُفناكوش في موعد {{2}}. لو لسه محتاجين متابعة، ردّوا على الرسالة وهنحجزلكم في أقرب وقت مناسب.
no_show_followup | growell_no_show | first_name, date
```

## 9. A family that has not come for a while — `growell_recall` · Marketing

```
اطمنّا على {{1}} 🌱 آخر زيارة كانت {{2}}. لو حابين متابعة أو استشارة، إحنا في {{3}} تحت أمركم — ردّوا على الرسالة وهنحجزلكم.
```

```
growell_recall | ar | اطمنّا على {{1}} 🌱 آخر زيارة كانت {{2}}. لو حابين متابعة أو استشارة، إحنا في {{3}} تحت أمركم — ردّوا على الرسالة وهنحجزلكم.
patient_recall | growell_recall | first_name, date, clinic
```

## 10. Turn coming up — `growell_queue_near` · Utility

```
من {{1}}: دور {{2}} عند {{3}} قرّب — رقم {{4}}، وفاضل قبلكم {{5}}. ياريت تكونوا في العيادة.
```

```
growell_queue_near | ar | من {{1}}: دور {{2}} عند {{3}} قرّب — رقم {{4}}، وفاضل قبلكم {{5}}. ياريت تكونوا في العيادة.
queue_near | growell_queue_near | clinic, patient, doctor, queue, ahead
```

## 11. Lab result ready (link) — `growell_lab_result` · Utility

```
نتيجة تحاليل {{1}} من {{2}} جاهزة. تقدروا تفتحوها من هنا: {{3}} هيطلب منكم تاريخ ميلاد الطفل، واللينك شغال {{4}} يوم.
```

```
growell_lab_result | ar | نتيجة تحاليل {{1}} من {{2}} جاهزة. تقدروا تفتحوها من هنا: {{3}} هيطلب منكم تاريخ ميلاد الطفل، واللينك شغال {{4}} يوم.
lab_result | growell_lab_result | patient, clinic, link, days
```

## 12. Prescription copy — `growell_rx_copy` · Utility

```
روشتة {{1}} من {{2}} — {{3}}. تقدروا تفتحوها وتطبعوها من هنا: {{4}} سلامته وعافيته.
```

```
growell_rx_copy | ar | روشتة {{1}} من {{2}} — {{3}}. تقدروا تفتحوها وتطبعوها من هنا: {{4}} سلامته وعافيته.
rx_copy | growell_rx_copy | patient, clinic, doctor, link
```

## 13. Complaint received — `growell_complaint_received` · Utility

```
أهلاً {{1}}، كلامكم وصل لخدمة العملاء في {{2}} واتسجّل برقم {{3}}. هنتواصل معاكم خلال {{4}} ساعة — ولو حبيتوا تسألوا، اذكروا الرقم ده.
```

```
growell_complaint_received | ar | أهلاً {{1}}، كلامكم وصل لخدمة العملاء في {{2}} واتسجّل برقم {{3}}. هنتواصل معاكم خلال {{4}} ساعة — ولو حبيتوا تسألوا، اذكروا الرقم ده.
complaint_received | growell_complaint_received | first_name, clinic, number, hours
```

---

## English versions (for later)

The program does not yet keep a language per family, so the automatic
messages leave in Arabic. When it does, the same names are submitted again
with language **English (en)**:

| Name | English body |
|---|---|
| `growell_appt_confirm` | Hello, {{1}}'s appointment at {{2}} is confirmed for {{3}} at {{4}} with {{5}}. Queue number: {{6}}. Wishing you good health. |
| `growell_appt_reminder` | A reminder from {{1}}: {{2}} has an appointment on {{3}} at {{4}} with {{5}}. If the time no longer suits you, please reply to this message. |
| `growell_visit_survey` | Hello, thank you for visiting {{1}} with {{2}}. Your opinion of {{3}}'s visit matters to us and takes a minute: {{4}} Thank you for your time. |
| `growell_birthday` | Happy birthday, {{1}}! 🎉 The {{2}} family wishes you a happy day and lasting health. 🎂 |
| `growell_vaccine_due` | A reminder from {{1}}: {{2}}'s vaccine {{3}} ({{4}}) is due on {{5}}. Please book at a time that suits you. |
| `growell_vaccine_given` | {{1}} has been vaccinated — {{2}} ({{3}}). The next dose is due on {{4}}. With regards from {{5}}. |
| `growell_followup_due` | A reminder from {{1}}: {{2}} asked to see {{3}} again on {{4}}. If you have not booked yet, reply and we will book for you. |
| `growell_no_show` | Checking on {{1}} 🌱 We missed you at the appointment on {{2}}. If you still need a follow-up, reply and we will book the earliest time that suits you. |
| `growell_recall` | Checking on {{1}} 🌱 The last visit was on {{2}}. If you would like a follow-up or a consultation, {{3}} is here for you — reply and we will book. |
| `growell_queue_near` | From {{1}}: {{2}}'s turn with {{3}} is near — number {{4}}, with {{5}} ahead of you. Please be at the clinic. |
| `growell_lab_result` | {{1}}'s lab results from {{2}} are ready. Open them here: {{3}} You will be asked for the child's date of birth; the link works for {{4}} days. |
| `growell_rx_copy` | {{1}}'s prescription from {{2}} — {{3}}. Open and print it here: {{4}} Wishing a quick recovery. |
| `growell_complaint_received` | Hello {{1}}, your words reached customer service at {{2}} and were recorded as number {{3}}. We will contact you within {{4}} hours — quote that number if you ask. |
