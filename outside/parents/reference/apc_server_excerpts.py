# flake8: noqa — excerpts from the vaccination unit's program (FastAPI): a reference only, never run or imported.
# مقتطفات من برنامج «إدارة وحدة التطعيمات» (FastAPI) — للمرجعية بس، مش للنسخ كما هي.
# الفكرة واللي اتجرّب في الشغل الحقيقي. شوف PARENTS_ONLINE_PLAN.md قسم «التشفير» للتحسينات المطلوبة في PediaPro.

def _pubcert_last4(phone):
    d = re.sub(r"\D", "", str(phone or ""))
    return d[-4:] if len(d) >= 8 else ""

def _pubcert_first3(phone):
    """أول ٣ أرقام من الموبايل (010/011/012/015) — تلميح للأم من غير ما نكشف آخر ٤ أرقام (اللي هي جزء من الباسورد)."""
    d = re.sub(r"\D", "", str(phone or ""))
    if d.startswith("20") and len(d) >= 12: d = "0" + d[2:]
    if len(d) == 10 and d.startswith("1"): d = "0" + d
    return d[:3] if (len(d) == 11 and d.startswith("01")) else ""

def _pubcert_encrypt(key_hex, pid, dob, plain: bytes):
    """dob هنا = «السر» اللي الأهل بيكتبوه: تاريخ الميلاد، أو تاريخ الميلاد|آخر ٤ أرقام من الموبايل."""
    import hashlib as _h, hmac as _hm
    k = _h.sha256(bytes.fromhex(key_hex) + dob.encode()).digest()
    nonce = secrets.token_bytes(16)
    ks = _h.shake_256(b"apc-ks" + k + nonce).digest(len(plain))
    ct = (int.from_bytes(plain, 'big') ^ int.from_bytes(ks, 'big')).to_bytes(len(plain), 'big') if plain else b''
    tag = _hm.new(_h.sha256(b"apc-mac" + k).digest(), nonce + ct, _h.sha256).digest()
    check = _h.sha256(f"apc-dob:{pid}:{dob}".encode()).hexdigest()
    return nonce, ct, tag, check

def _pubcert_http(method, url, token, body=None, timeout=25):
    import urllib.request, json as _json
    data = _json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Authorization": "Bearer " + token, "Content-Type": "application/json",
                                          "User-Agent": "APC-Vaccination/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, r.read().decode("utf-8", "replace")

def _kid_ref(pub_key, pid):
    import hmac as _hm, hashlib as _hs
    return _hm.new(bytes.fromhex(pub_key), ("kid:" + str(pid)).encode(), _hs.sha256).hexdigest()[:12]

def _creq_block(db, pid, lang, ref):
    """زرار «اطلب شهادة» + حالة آخر طلب، جوه كارت الطفل في صفحة الأهل."""
    import html as _h
    E = _h.escape; en = lang == "en"; L = (lambda a, e: e if en else a)
    _creq_tables(db); cfg = _creq_cfg(db); pc = _pubcert_cfg(db)
    r = db.execute("SELECT * FROM cert_requests WHERE patient_id=? AND status IN ('new','done') ORDER BY id DESC LIMIT 1", (str(pid),)).fetchone()
    fmt = lambda s: str(s or "")[:10]
    if r and r["status"] == "new":
        return (f'<div class="rqb"><div class="st">📄 {L("طلبتوا شهادة تطعيمات يوم", "You requested a vaccination certificate on")} {E(fmt(r["at"]))}</div>'
                f'<small>{L("المركز بيجهّزها — هنبلغكم لما تجهز.", "The center is preparing it — we will let you know when it is ready.")}</small></div>')
    if r and r["status"] == "done" and r["cert_id"]:
        c = db.execute("SELECT cert_number, paid, issued_at, COALESCE(pub_id,'') pub_id, COALESCE(pub_key,'') pub_key FROM certificates WHERE id=?", (r["cert_id"],)).fetchone()
        try: recent = c and (date.today() - date.fromisoformat(str(c["issued_at"])[:10])).days <= 60
        except Exception: recent = bool(c)
        if c and recent:
            show = (cfg["pay"] == "later" or c["paid"]) and c["pub_id"] and c["pub_key"] and pc["base"]
            if show:
                url = f'{pc["base"]}/c/{c["pub_id"]}#{c["pub_key"]}'
                return (f'<div class="rqb"><div class="st ok">✅ {L("الشهادة جاهزة", "The certificate is ready")} ({E(c["cert_number"])})</div>'
                        f'<button class="go" data-go="{E(url)}">📄 {L("افتح الشهادة", "Open the certificate")}</button>'
                        f'<small>{L("بتتفتح بنفس تاريخ الميلاد وآخر ٤ أرقام.", "It opens with the same date of birth and last 4 digits.")}</small></div>')
            msg = (L("ادفعوا واستلموها من الاستقبال — والنسخة الأونلاين بتظهر هنا بعد الدفع.", "Pay and collect it at reception — the online copy appears here after payment.")
                   if not c["paid"] else L("استلموها من الاستقبال.", "Collect it at reception."))
            return (f'<div class="rqb"><div class="st ok">✅ {L("الشهادة جاهزة", "The certificate is ready")} ({E(c["cert_number"])})</div>'
                    f'<small>{msg}</small></div>')
    if not cfg["on"]:
        return ""
    return (f'<div class="rqb"><button data-ref="{E(ref)}">📄 {L("اطلب شهادة تطعيمات رسمية", "Request an official vaccination certificate")}</button>'
            f'<small>{L("الطلب بيوصل للاستقبال، والشهادة بتتجهز في المركز. الدفع والاستلام من الاستقبال.", "The request goes to reception and the certificate is prepared at the center. Payment and collection at reception.")}</small></div>')

def _creq_pull(db):
    """يسحب الطلبات الجديدة من Cloudflare، يسجّلها هنا، ويبعت إشعار للاستقبال."""
    import json as _json
    pc = _pubcert_cfg(db)
    if not (pc["enabled"] and pc["base"] and pc["token"]):
        return 0
    if not _creq_lock.acquire(blocking=False):
        return 0
    try:
        _creq_tables(db)
        st, txt = _pubcert_http("GET", f"{pc['base']}/api/reqs", pc["token"], timeout=30)
        if st != 200:
            return 0
        reqs = (_json.loads(txt or "{}") or {}).get("reqs") or []
        new, pids = 0, set()
        for q in reqs:
            key = str(q.get("key") or "")
            if not key: continue
            pid = _creq_resolve(db, q.get("k"), q.get("id"), q.get("ref") or "")
            dup = pid and db.execute("SELECT 1 FROM cert_requests WHERE patient_id=? AND status='new'", (pid,)).fetchone()
            if not dup:
                cur = db.execute("INSERT OR IGNORE INTO cert_requests(rkey,patient_id,kind,page_id,at,lang) VALUES(?,?,?,?,?,?)",
                                 (key, pid, q.get("k") or "", q.get("id") or "", _creq_local(q.get("at")), q.get("lang") or "ar"))
                if cur.rowcount: new += 1; pids.add(pid)
            db.commit()
            try: _pubcert_http("DELETE", f"{pc['base']}/api/reqs", pc["token"], {"key": key}, timeout=20)
            except Exception as e: print("cert req delete:", e)
        if new:
            names = []
            for pid in pids:
                r = db.execute("SELECT patient_name FROM patients WHERE patient_id=?", (pid,)).fetchone()
                names.append((r["patient_name"] if r else "") or pid or "؟")
            for u in db.execute("SELECT id, role, page_permissions FROM users WHERE COALESCE(active,1)=1").fetchall():
                try: pp = _json.loads(u["page_permissions"] or "null")
                except Exception: pp = None
                if u["role"] == "admin" or (isinstance(pp, dict) and "add" in (pp.get("certs") or [])):
                    notify(db, u["id"], "cert_request", f"📄 {new} طلب شهادة من صفحات الأهل", "، ".join(names)[:200], "📄")
            db.commit()
            for pid in pids:
                if pid: _profile_refresh_async(pid)
        return new
    finally:
        _creq_lock.release()

def _creq_close(db, pid, cert_id, user):
    _creq_tables(db)
    cur = db.execute("UPDATE cert_requests SET status='done', cert_id=?, handled_by=?, handled_at=datetime('now','localtime') "
                     "WHERE patient_id=? AND status='new'", (cert_id, user.get("username", ""), str(pid)))
    db.commit()
    return cur.rowcount > 0

def _fam_suggest(db, pid, exclude=()):
    """إخوات محتملين: من «مراجعة الإخوات» (مؤكَّد/غالباً/بالاسم) + نفس رقم الموبايل. الاستقبال بيأكّد."""
    _fam_tables(db)
    pid = str(pid); found = {}
    try:
        for sib, st in ((_signals(db).get("fam") or {}).get(pid) or {}).items():
            found[str(sib)] = {"confirmed": "confirmed", "likely": "likely"}.get(st, "name")
    except Exception as e:
        print("family suggest sig:", e)
    p = db.execute("SELECT phone FROM patients WHERE patient_id=?", (pid,)).fetchone()
    key = _fam_phone_key(p["phone"] if p else "")
    if key:
        for r in db.execute("SELECT patient_id, phone FROM patients WHERE phone LIKE ?", ("%" + key[-8:],)).fetchall():
            if _fam_phone_key(r["phone"]) == key and str(r["patient_id"]) != pid:
                sp = str(r["patient_id"])
                found[sp] = found.get(sp) if found.get(sp) in ("confirmed", "likely") else "phone"
    rank = {"confirmed": 0, "likely": 1, "phone": 2, "name": 3}
    out = []
    for sp, why in sorted(found.items(), key=lambda kv: rank[kv[1]]):
        if sp in exclude: continue
        r = db.execute("""SELECT p.patient_id, COALESCE(p.patient_name,'') name, COALESCE(p.dob,'') dob, m.fid
                          FROM patients p LEFT JOIN family_members m ON m.patient_id=p.patient_id WHERE p.patient_id=?""", (sp,)).fetchone()
        if r:
            out.append({"patient_id": r["patient_id"], "name": r["name"], "dob": str(r["dob"])[:10], "in_family": r["fid"], "why": why})
    return out[:12]

def _fam_secrets(db, f, kids):
    if f["auth"] == "code":
        code = f["code"] or ""
        if not re.fullmatch(r"\d{6}", code):
            code = "%06d" % secrets.randbelow(10 ** 6)
            db.execute("UPDATE families SET code=? WHERE fid=?", (code, f["fid"]))
        return ["code:" + code], ""
    l4s = [x for x in (_pubcert_last4(k["phone"]) for k in kids) if x]
    l4 = max(set(l4s), key=l4s.count) if l4s else ""
    return sorted({str(k["dob"])[:10] + ("|" + l4 if l4 else "") for k in kids}), l4

def _fam_encrypt(pub_id, key_hex, secs, payload: bytes):
    """تشفير بمفتاح عشوائي، والمفتاح متغلّف بكل سر لوحده (أي سر صحيح يفتح)."""
    import hashlib as _hs, hmac as _hm
    ck = secrets.token_bytes(32); nonce = secrets.token_bytes(16)
    ks = _hs.shake_256(b"apc-ks" + ck + nonce).digest(len(payload))
    ct = (int.from_bytes(payload, 'big') ^ int.from_bytes(ks, 'big')).to_bytes(len(payload), 'big')
    tag = _hm.new(_hs.sha256(b"apc-mac" + ck).digest(), nonce + ct, _hs.sha256).digest()
    wraps = []
    for sc in secs:
        k = _hs.sha256(bytes.fromhex(key_hex) + sc.encode()).digest()
        w = bytes(a ^ b for a, b in zip(ck, _hs.sha256(b"apc-wrap" + k).digest()))
        wraps.append({"check": _hs.sha256(f"apc-dob:{pub_id}:{sc}".encode()).hexdigest(), "w": w.hex()})
    return nonce, ct, tag, wraps

def _fam_publish(db, fid):
    import base64 as _b64, json as _json
    pc = _pubcert_cfg(db); cfg = _profile_cfg(db)
    f = _fam_row(db, fid)
    if not f: return {"ok": False, "error": "العيلة مش موجودة"}
    if not pc["enabled"] or not pc["base"] or not pc["token"]:
        return {"ok": False, "error": "النسخة الأونلاين مش مفعّلة من الإعدادات"}
    if not cfg["on"]: return {"ok": False, "error": "صفحات الأطفال متوقفة من الإعدادات"}
    if not f["enabled"]: return {"ok": False, "error": "صفحة العيلة متوقفة"}
    kids, exp = _fam_kids(db, f, cfg, pc)
    if not kids or not exp:
        msg = ("مفيش طفل في العيلة صفحته شغالة — شغّل صفحة طفل واحد على الأقل، أو خلّي التفعيل «للعيلة كلها»" if f["mode"] == "kids"
               else "مدة تفعيل العيلة خلصت أو مش متحددة")
        db.execute("UPDATE families SET pub_status='error', last_error=? WHERE fid=?", (msg, f["fid"])); db.commit()
        return {"ok": False, "error": msg}
    secs, l4 = _fam_secrets(db, f, kids)
    try: flu = any(_profile_flu_eligible(db, k["patient_id"], str(k["dob"])[:10]) for k in kids)
    except Exception: flu = False
    payload = _json.dumps({"v": 3, "kind": "f", "name": f["name"] or "", "cert": "", "kids": len(kids),
                           "extra": _fam_html(db, kids, "ar", f["pub_key"]), "extra_en": _fam_html(db, kids, "en", f["pub_key"]), "flu": 1 if flu else 0,
                           "updated": datetime.now().strftime("%Y-%m-%d %H:%M")}, ensure_ascii=False).encode("utf-8")
    nonce, ct, tag, wraps = _fam_encrypt(f["pub_id"], f["pub_key"], secs, payload)
    exp_epoch = int(datetime.combine(exp + timedelta(days=1), datetime.min.time()).timestamp())
    body = {"ct": _b64.b64encode(ct).decode(), "nonce": nonce.hex(), "tag": tag.hex(), "check": wraps[0]["check"],
            "wraps": wraps, "exp": exp_epoch, "cert": "", "ph": 1 if l4 else 0, "code": 1 if f["auth"] == "code" else 0,
            "hint": next((_pubcert_first3(k["phone"]) for k in kids if l4 and _pubcert_last4(k["phone"]) == l4), "")}
    try:
        st, txt = _pubcert_http("PUT", f"{pc['base']}/api/f/{f['pub_id']}", pc["token"], body)
        ok = st == 200
    except Exception as e:
        ok, txt = False, str(e)
    if not ok and "404" in str(txt):
        txt = "صفحة Cloudflare محتاجة تتحدّث للنسخة اللي فيها صفحات العيلة"
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    db.execute("UPDATE families SET pub_at=?, pub_status=?, last_error=?, expires=? WHERE fid=?",
               (now, "ok" if ok else "error", "" if ok else str(txt)[:200], exp.isoformat(), f["fid"]))
    db.commit()
    return {"ok": ok, "error": "" if ok else ("مقدرتش أرفع صفحة العيلة — " + str(txt)[:140]), "kids": len(kids), "expires": exp.isoformat()}
