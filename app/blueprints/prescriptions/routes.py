"""Drugs & prescriptions (clinic): catalogue, writing, safety alerts, print."""
import os
from datetime import datetime, timedelta

from flask import (
    abort, current_app, flash, g, jsonify, redirect, render_template, request,
    url_for,
)
from flask_login import current_user, login_required
from sqlalchemy import or_

from app.blueprints.prescriptions import prescriptions_bp
from app.extensions import db
from app.i18n import t
from app.models import (
    DRUG_FORMS,
    INVESTIGATION_KINDS,
    ActivityLog,
    Drug,
    DrugClass,
    DrugInteraction,
    GenericDrug,
    Investigation,
    Patient,
    Prescription,
    PrescriptionInvestigation,
    PrescriptionItem,
    RxPrintTemplate,
    User,
)
from app.utils.decorators import admin_required, client_ip, module_required, medical_settings_required
from app.utils.paging import paginate
from app.utils import rx_complete
from app.utils.rx_shorthand import FREQUENCIES, expand_line
from app.models.visit import SIDES as _SIDES

MODULE = "prescriptions"


def _side_for(kind, side):
    """`ICD.17` (هـ) — ناحية للأشعة بس، ومن القايمة بس؛ غير كده ``None``.

    ``None`` معناها «محدّش قال» — والطلب بيتقري ناقص في الزيارة، مش
    بيترفض هنا: روشتة بتترفض علشان خانة هي روشتة بتتكتب على ورقة.
    """
    side = (side or "").strip()
    return side if (kind == "imaging" and side in _SIDES) else None


def interaction_warnings(drug_ids):
    """Interaction rows among the given drug ids — matched by GENERIC so every
    brand of an interacting generic is caught (not just the seeded pair)."""
    ids = [int(i) for i in drug_ids if i]
    if len(ids) < 2:
        return []
    drugs = Drug.query.filter(Drug.id.in_(ids)).all()
    generics = {(d.generic_name or "").strip() for d in drugs if d.generic_name}
    if len(generics) < 2:
        return []
    out, seen = [], set()
    for r in DrugInteraction.query.all():
        ga = (r.drug_a.generic_name or "").strip() if r.drug_a else ""
        gb = (r.drug_b.generic_name or "").strip() if r.drug_b else ""
        if ga and gb and ga != gb and ga in generics and gb in generics:
            key = tuple(sorted((ga, gb)))
            if key not in seen:
                seen.add(key)
                out.append(r)
    return out


@prescriptions_bp.route("/interactions/check")
@module_required(MODULE)
def interactions_check():
    """JSON: live safety for what is on the prescription right now — the
    paediatric dose for *this* child per line, plus interactions between the
    ingredients (with severity and the alternative to use instead)."""
    from app.utils.rx_safety import as_json
    from app.utils.rx_safety import check as rx_check

    raw = (request.args.get("ids") or "").split(",")
    ids = [int(x) for x in raw if x.strip().isdigit()]
    names = [n for n in (request.args.get("names") or "").split("|") if n.strip()]
    # Durations in the same order the items are built below: the chosen drugs
    # first, then the hand-typed names. **Empties are kept**, unlike `names` —
    # an empty duration is the whole point of the course check, not a blank to
    # be filtered out. Absent altogether means the caller does not send them
    # and nothing about that screen changes.
    durations = (request.args.get("durations") or "").split("|") \
        if request.args.get("durations") is not None else []
    lang = getattr(g, "lang", "ar")
    patient = (db.session.get(Patient, request.args.get("patient_id", type=int))
               if request.args.get("patient_id", type=int) else None)
    drugs = {d.id: d for d in Drug.query.filter(Drug.id.in_(ids)).all()} if ids else {}
    items = [{"name": drugs[i].label(lang), "drug": drugs[i]}
             for i in ids if i in drugs]
    items += [{"name": n.strip()} for n in names]
    for index, item in enumerate(items):
        if index < len(durations):
            item["duration"] = durations[index]
    result = rx_check(items, patient=patient,
                      weight_kg=request.args.get("weight", type=float),
                      age_months=request.args.get("age_months", type=int), lang=lang)
    data = as_json(result, lang)
    # Kept for the existing caller: the old shape listed interactions only.
    data["warnings"] = data["interactions"]
    return jsonify(data)


@prescriptions_bp.route("/")
@module_required(MODULE)
def index():
    pagination = paginate(Prescription.query.order_by(Prescription.id.desc()))
    return render_template("prescriptions/index.html", pagination=pagination,
                           prescriptions=pagination.items)


# ================================================ drug reference (المرجع) ===
@prescriptions_bp.route("/drugbook")
@module_required(MODULE)
def drugbook():
    """The drug reference, browsed the way it is organised: class → active
    ingredient → the trade names that carry it. Searching cuts across all
    three, because a doctor types whichever name comes to mind first."""
    q = (request.args.get("q") or "").strip()
    class_id = request.args.get("class_id", type=int)
    classes = (DrugClass.query.filter_by(is_active=True)
               .order_by(DrugClass.sort_order, DrugClass.name_ar).all())
    query = GenericDrug.query.filter_by(is_active=True)
    if class_id:
        query = query.filter(GenericDrug.class_id == class_id)
    if q:
        like = f"%{q}%"
        query = query.outerjoin(Drug, Drug.generic_id == GenericDrug.id).filter(or_(
            GenericDrug.name_ar.ilike(like), GenericDrug.name_en.ilike(like),
            GenericDrug.atc_code.ilike(like), Drug.trade_name.ilike(like)))
    # Paged rather than cut off at 300: the reference holds tens of thousands
    # of ingredients, and a doctor who searches and finds nothing has no way
    # to tell "not on file" from "past the limit".
    pagination = paginate(query.order_by(GenericDrug.name_en).distinct())
    counts = {}
    for c in classes:
        counts[c.id] = GenericDrug.query.filter_by(class_id=c.id,
                                                   is_active=True).count()
    return render_template("prescriptions/drugbook.html", classes=classes,
                           generics=pagination.items, pagination=pagination,
                           counts=counts, q=q, class_id=class_id)


@prescriptions_bp.route("/drugbook/<int:generic_id>")
@module_required(MODULE)
def drugbook_generic(generic_id):
    """One active ingredient: dosing by weight and by age, the safety limits,
    the brands that carry it — and a calculator wired to a real patient when
    one is passed in (?patient_id=), so the weight and age are the child's."""
    from app.utils.dosing import age_months_of, calculate, latest_weight

    generic = db.get_or_404(GenericDrug, generic_id)
    patient = (db.session.get(Patient, request.args.get("patient_id", type=int))
               if request.args.get("patient_id", type=int) else None)
    weight = request.args.get("weight", type=float)
    age_months = request.args.get("age_months", type=int)
    if patient is not None:
        if weight is None:
            weight = latest_weight(patient)
        if age_months is None:
            age_months = age_months_of(patient)
    product = (db.session.get(Drug, request.args.get("product_id", type=int))
               if request.args.get("product_id", type=int) else None)
    result = (calculate(generic, weight_kg=weight, age_months=age_months,
                        product=product)
              if (weight is not None or age_months is not None) else None)
    interactions = (DrugInteraction.query
                    .join(Drug, or_(DrugInteraction.drug_a_id == Drug.id,
                                    DrugInteraction.drug_b_id == Drug.id))
                    .filter(Drug.generic_id == generic.id).distinct().all())
    from app.utils import dose_gaps as gaps

    return render_template("prescriptions/drugbook_generic.html", generic=generic,
                           patient=patient, weight=weight, age_months=age_months,
                           product=product, result=result,
                           interactions=interactions,
                           may_write_dose=gaps.may_write(current_user),
                           from_gaps=request.args.get("from") == "gaps")


@prescriptions_bp.route("/dose-gaps")
@module_required(MODULE)
def dose_gaps():
    """The drugs this clinic writes most with no dose by weight behind them —
    most first, each with the door to write its rule (``utils/dose_gaps``)."""
    from datetime import date as _date

    from app.utils import dose_gaps as gaps

    start, end = gaps.window()
    try:
        start = _date.fromisoformat(request.args.get("from") or "") or start
    except ValueError:
        pass
    try:
        end = _date.fromisoformat(request.args.get("to") or "") or end
    except ValueError:
        pass
    return render_template("prescriptions/dose_gaps.html", data=gaps.report(start, end),
                           date_from=start, date_to=end,
                           may_write=gaps.may_write(current_user))


@prescriptions_bp.route("/drugbook/<int:generic_id>/dose", methods=["POST"])
@module_required(MODULE)
def drugbook_dose(generic_id):
    """A doctor writes an ingredient's dose by weight, with its reference."""
    import json as _json

    from flask import abort

    from app.models import ActivityLog
    from app.utils import dose_gaps as gaps

    if not gaps.may_write(current_user):
        abort(403)
    generic = db.get_or_404(GenericDrug, generic_id)
    try:
        changed = gaps.write_rule(generic, request.form)
    except gaps.RuleError as why:
        db.session.rollback()
        flash(t("dose_gaps.err_" + str(why)), "error")
        return redirect(url_for("prescriptions.drugbook_generic", generic_id=generic.id) + "#dose-rule")
    ActivityLog.record("drugbook.dose_rule", user_id=current_user.id, entity="generic_drug",
                       entity_id=generic.id,
                       detail=_json.dumps({k: [str(a), str(b)] for k, (a, b) in changed.items()},
                                          ensure_ascii=False)[:2000])
    db.session.commit()
    flash(t("dose_gaps.saved"), "success")
    back = request.form.get("back")
    if back == "gaps":
        return redirect(url_for("prescriptions.dose_gaps"))
    return redirect(url_for("prescriptions.drugbook_generic", generic_id=generic.id))


def _backup_first(reason):
    """A copy before the drug guide changes in bulk (SECURITY_PLAN أ-١).
    False — and a message — when it could not be taken."""
    from app.utils.backups import BackupFirstFailed, backup_before

    try:
        backup_before(reason)
    except BackupFirstFailed:
        flash(t("backups.before_failed"), "danger")
        return False
    return True


@prescriptions_bp.route("/drugbook/import", methods=["GET", "POST"])
@medical_settings_required
def drugbook_import():
    """Bring in a real drug list (EDA export, supplier or pharmacy file).

    The seeded catalogue is a working set; the market is thousands of items.
    A file is read one product per row — trade name + strength — naming its
    ingredient and class, and anything missing is created as it reads, so one
    file can build the whole tree. Preview first, then import: numbers before
    a live catalogue changes.

    A published national register runs to tens of thousands of rows, which is a
    long wait in a browser tab and a request that may time out halfway; for
    those there is ``flask import-drugs <file>``, which does the same work and
    says what it did."""
    from app.utils.drugbook_import import import_rows, parse

    summary = errors = None
    preview = request.form.get("mode") != "import"
    if request.method == "POST":
        file = request.files.get("file")
        if not file or not file.filename:
            flash(t("drugbook.import_need_file"), "danger")
            return redirect(url_for("prescriptions.drugbook_import"))
        raw = file.read()
        rows, errors = parse(raw)
        if not rows and _mappable(file.filename):
            # We don't recognise this file's headers. That is not a reason to
            # refuse it — a pharmacy's own price list is still the clinic's
            # data. Ask which column is which.
            mapped = _offer_mapping(file, raw)
            if mapped is not None:
                return mapped
        if not rows:
            flash(t("drugbook.import_no_rows"), "warning")
        elif not preview and not _backup_first("preimport"):
            return redirect(url_for("prescriptions.drugbook_import"))
        else:
            summary = import_rows(
                rows, dry_run=preview,
                create_classes=bool(request.form.get("create_classes")))
            if preview:
                flash(t("drugbook.import_preview_done"), "info")
            else:
                db.session.commit()
                ActivityLog.record("drugbook.import", user_id=current_user.id,
                                   entity="drug", detail=str(summary["rows"]),
                                   ip_address=client_ip())
                db.session.commit()
                flash(t("drugbook.import_done")
                      .replace("{n}", str(summary["brands"])), "success")
    counts = {
        "classes": DrugClass.query.count(),
        "generics": GenericDrug.query.count(),
        "brands": Drug.query.count(),
    }
    return render_template("prescriptions/drugbook_import.html", summary=summary,
                           errors=errors, preview=preview, counts=counts)


@prescriptions_bp.route("/drugbook/import/template")
@medical_settings_required
def drugbook_template():
    """The blank CSV to fill in (UTF-8 with a BOM so Excel opens it right)."""
    from flask import Response

    from app.utils.drugbook_import import template_csv

    return Response(
        template_csv(), mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=drugbook-template.csv"})


@prescriptions_bp.route("/drugbook/product/<int:drug_id>", methods=["GET", "POST"])
@module_required(MODULE)
def drugbook_product(drug_id):
    """One product: its package photo, its leaflet, its price — and the
    cheaper alternatives carrying the same active ingredient.

    The photo is what a parent recognises on the pharmacy shelf, the leaflet
    is what the doctor checks before prescribing, and the price is the
    question every family asks. Editing needs settings access; reading
    doesn't — the doctor must be able to look, and to answer "is there a
    cheaper one?" without leaving the screen."""
    from datetime import datetime

    from app.utils.uploads import remove_drug_media, save_drug_media

    drug = db.get_or_404(Drug, drug_id)
    if request.method == "POST":
        if not current_user.can_access("settings"):
            from flask import abort
            abort(403)
        action = (request.form.get("action") or "").strip()
        if action == "price":
            price = request.form.get("price", type=float)
            drug.price = price if price and price > 0 else None
            drug.price_updated_at = datetime.utcnow() if drug.price else None
            drug.pack_size = (request.form.get("pack_size") or "").strip() or None
            drug.barcode = (request.form.get("barcode") or "").strip() or None
            drug.manufacturer = (request.form.get("manufacturer") or "").strip() or None
            flash(t("drugbook.price_saved"), "success")
        elif action in ("image", "leaflet"):
            stored = save_drug_media(request.files.get("file"))
            if stored is None:
                flash(t("drugbook.bad_file"), "danger")
            else:
                remove_drug_media(getattr(drug, action))
                setattr(drug, action, stored)
                flash(t("drugbook.file_saved"), "success")
        elif action in ("image_delete", "leaflet_delete"):
            field = action.split("_")[0]
            remove_drug_media(getattr(drug, field))
            setattr(drug, field, None)
            flash(t("drugbook.file_removed"), "info")
        db.session.commit()
        return redirect(url_for("prescriptions.drugbook_product", drug_id=drug.id))

    return render_template("prescriptions/drugbook_product.html", drug=drug,
                           alternatives=drug.alternatives())


def _mappable(filename):
    """Only a sheet can be mapped; a JSON payload names its own fields."""
    return (filename or "").lower().rsplit(".", 1)[-1] in ("csv", "xlsx")


# An upload that was never mapped is abandoned work, and a folder that only
# ever grows is a slow leak on a clinic PC.
STASH_HOURS = 6


def _drug_import_tmp():
    folder = os.path.join(current_app.instance_path, "drug_imports")
    os.makedirs(folder, exist_ok=True)
    _sweep_stashes(folder)
    return folder


def _sweep_stashes(folder, hours=STASH_HOURS):
    import time

    cutoff = time.time() - hours * 3600
    for name in os.listdir(folder):
        path = os.path.join(folder, name)
        try:
            if os.path.isfile(path) and os.path.getmtime(path) < cutoff:
                os.remove(path)
        except OSError:
            pass


def _offer_mapping(file, raw):
    """Show the column-mapping screen for a file we couldn't read blind."""
    import io as _io
    import json as _json
    import uuid as _uuid

    from werkzeug.datastructures import FileStorage

    from app.utils.drugbook_import import FIELDS, guess_mapping
    from app.utils.imports import read_matrix

    headers, data_rows, error = read_matrix(
        FileStorage(stream=_io.BytesIO(raw), filename=file.filename))
    if error or not headers or not data_rows:
        return None

    token = _uuid.uuid4().hex
    with open(os.path.join(_drug_import_tmp(), f"{token}.json"), "w",
              encoding="utf-8") as fh:
        _json.dump({"headers": headers, "rows": data_rows,
                    "filename": file.filename}, fh, ensure_ascii=False,
                   default=str)
    return render_template(
        "prescriptions/drugbook_map.html", token=token, headers=headers,
        filename=file.filename, fields=FIELDS, guess=guess_mapping(headers),
        sample=data_rows[:5], total=len(data_rows))


@prescriptions_bp.route("/drugbook/import/map", methods=["POST"])
@medical_settings_required
def drugbook_import_map():
    """Read the file again through the columns the user just named."""
    import json as _json

    from app.utils.drugbook_import import (FIELDS, REQUIRED_FIELDS,
                                           import_rows, rows_from_matrix)

    token = (request.form.get("token") or "").strip()
    if not token.isalnum():
        flash(t("drugbook.import_expired"), "warning")
        return redirect(url_for("prescriptions.drugbook_import"))
    stash = os.path.join(_drug_import_tmp(), f"{token}.json")
    if not os.path.isfile(stash):
        flash(t("drugbook.import_expired"), "warning")
        return redirect(url_for("prescriptions.drugbook_import"))
    with open(stash, encoding="utf-8") as fh:
        payload = _json.load(fh)

    headers = payload["headers"]
    mapping = {}
    for key, _required, _sample in FIELDS:
        rawval = (request.form.get(f"map_{key}") or "").strip()
        if not rawval:
            continue
        try:
            idx = int(rawval)
        except ValueError:
            continue
        if 0 <= idx < len(headers):
            mapping[key] = idx

    missing = [k for k in REQUIRED_FIELDS if k not in mapping]
    if missing:
        flash(t("drugbook.import_map_required"), "danger")
        return render_template(
            "prescriptions/drugbook_map.html", token=token, headers=headers,
            filename=payload.get("filename", ""), fields=FIELDS,
            guess=mapping, sample=payload["rows"][:5],
            total=len(payload["rows"]), missing=missing)

    rows, errors = rows_from_matrix(headers, payload["rows"], mapping)
    preview = request.form.get("mode") != "import"
    summary = None
    if rows and not preview and not _backup_first("preimport"):
        return redirect(url_for("prescriptions.drugbook_import"))
    if rows:
        summary = import_rows(
            rows, dry_run=preview,
            create_classes=bool(request.form.get("create_classes")))
        if preview:
            flash(t("drugbook.import_preview_done"), "info")
        else:
            db.session.commit()
            os.remove(stash)
            ActivityLog.record("drugbook.import", user_id=current_user.id,
                               entity="drug", detail=str(summary["rows"]),
                               ip_address=client_ip())
            db.session.commit()
            flash(t("drugbook.import_done")
                  .replace("{n}", str(summary["brands"])), "success")
    counts = {"classes": DrugClass.query.count(),
              "generics": GenericDrug.query.count(),
              "brands": Drug.query.count()}
    return render_template("prescriptions/drugbook_import.html",
                           summary=summary, errors=errors, preview=preview,
                           counts=counts, mapped_token=(token if preview else None),
                           mapping=mapping)


# ------------------------------------------------- saved prescriptions -----
def visible_presets(user=None):
    """The saved sets this doctor may use: theirs, shared, and the clinic's."""
    from app.models import RxPreset

    user = user or current_user
    rows = (RxPreset.query.filter(RxPreset.is_active.is_(True))
            .order_by(RxPreset.use_count.desc(), RxPreset.name).all())
    return [p for p in rows if p.visible_to(user)]


def _auto_preset(preset_id):
    from app.models import RxPreset

    row = db.session.get(RxPreset, preset_id) if preset_id else None
    return row.id if row is not None and row.is_active and row.visible_to(current_user) else None


@prescriptions_bp.route("/presets")
@module_required(MODULE)
def presets():
    """Manage the sets — rename, edit the lines, share or delete."""
    return render_template("prescriptions/presets.html",
                           presets=visible_presets())


@prescriptions_bp.route("/presets/save", methods=["POST"])
@module_required(MODULE)
def preset_save():
    """Save the lines currently on the writer as a reusable set."""
    from app.models import RxPreset, RxPresetItem

    name = (request.form.get("name") or "").strip()
    if not name:
        flash(t("common.required") + ": " + t("presets.name"), "danger")
        return redirect(request.referrer or url_for("prescriptions.presets"))

    preset = RxPreset(name=name,
                      note=(request.form.get("note") or "").strip() or None,
                      diagnosis=(request.form.get("diagnosis") or "").strip() or None,
                      doctor_id=current_user.id,
                      is_shared=bool(request.form.get("is_shared")),
                      is_active=True)
    db.session.add(preset)
    db.session.flush()

    names = request.form.getlist("item_name")
    drug_ids = request.form.getlist("item_drug_id")
    doses = request.form.getlist("item_dose")
    freqs = request.form.getlist("item_frequency")
    durs = request.form.getlist("item_duration")
    instrs = request.form.getlist("item_instructions")
    for i, raw in enumerate(names):
        drug_name = (raw or "").strip()
        if not drug_name:
            continue
        try:
            did = int(drug_ids[i]) if i < len(drug_ids) and drug_ids[i] else None
        except (ValueError, TypeError):
            did = None
        written = expand_line({
            "dose": (doses[i].strip() if i < len(doses) else ""),
            "frequency": (freqs[i].strip() if i < len(freqs) else ""),
            "duration": (durs[i].strip() if i < len(durs) else ""),
        })
        preset.items.append(RxPresetItem(
            drug_id=did, drug_name=drug_name,
            dose=written["dose"] or None,
            frequency=written["frequency"] or None,
            duration=written["duration"] or None,
            instructions=(instrs[i].strip() if i < len(instrs) else "") or None))
    if not preset.items:
        db.session.rollback()
        flash(t("presets.need_items"), "warning")
        return redirect(request.referrer or url_for("prescriptions.presets"))
    db.session.commit()
    flash(t("presets.saved", name=preset.name), "success")
    return redirect(request.referrer or url_for("prescriptions.presets"))


@prescriptions_bp.route("/presets/<int:preset_id>/lines")
@module_required(MODULE)
def preset_lines(preset_id):
    """The set's medicines, shaped like the writer's own lines."""
    from app.models import RxPreset

    preset = db.get_or_404(RxPreset, preset_id)
    if not preset.visible_to(current_user):
        return jsonify({"ok": False}), 403
    # Applying it is the only use worth counting: opening the list isn't use.
    preset.use_count = (preset.use_count or 0) + 1
    db.session.commit()
    return jsonify({
        "ok": True, "name": preset.name, "diagnosis": preset.diagnosis or "",
        "lines": [{
            "drug_id": it.drug_id or "", "name": it.drug_name,
            "dose": it.dose or "", "frequency": it.frequency or "",
            "duration": it.duration or "",
            "instructions": it.instructions or "",
        } for it in preset.items],
    })


@prescriptions_bp.route("/presets/<int:preset_id>/edit", methods=["POST"])
@module_required(MODULE)
def preset_edit(preset_id):
    from app.models import RxPreset

    preset = db.get_or_404(RxPreset, preset_id)
    if not _may_edit_preset(preset):
        flash(t("presets.not_yours"), "warning")
        return redirect(url_for("prescriptions.presets"))
    preset.name = (request.form.get("name") or preset.name).strip()
    preset.note = (request.form.get("note") or "").strip() or None
    preset.diagnosis = (request.form.get("diagnosis") or "").strip() or None
    preset.is_shared = bool(request.form.get("is_shared"))
    preset.is_active = bool(request.form.get("is_active"))
    db.session.commit()
    flash(t("presets.updated"), "success")
    return redirect(url_for("prescriptions.presets"))


@prescriptions_bp.route("/presets/<int:preset_id>/delete", methods=["POST"])
@module_required(MODULE)
def preset_delete(preset_id):
    from app.models import RxPreset

    preset = db.get_or_404(RxPreset, preset_id)
    if not _may_edit_preset(preset):
        flash(t("presets.not_yours"), "warning")
        return redirect(url_for("prescriptions.presets"))
    db.session.delete(preset)
    db.session.commit()
    flash(t("presets.deleted"), "info")
    return redirect(url_for("prescriptions.presets"))


def _may_edit_preset(preset):
    """Its owner, or an admin. A shared set is still its author's to change —
    two doctors rarely treat a cold identically, and one quietly overwriting
    the other's habits is worse than a little duplication."""
    return (preset.doctor_id in (None, current_user.id)
            or current_user.role == "admin" or current_user.is_owner)


# ----------------------------------------------------- drug catalogue ------
@prescriptions_bp.route("/drugs")
@medical_settings_required
def drugs():
    q = (request.args.get("q") or "").strip()
    query = Drug.query
    if q:
        like = f"%{q}%"
        query = query.filter(or_(Drug.trade_name.ilike(like),
                                 Drug.trade_name_ar.ilike(like),
                                 Drug.generic_name.ilike(like)))
    # Narrowed by the clinic's own classes — the same fourteen the drug
    # reference is organised by, so the two screens speak one language.
    #
    # The first version of this offered the register's raw labels instead, and
    # that is how a clean screen came to have a 683-entry dropdown with
    # "5-HT3 ANTAGONIST.ANTI-EMETIC" next to "HAIR CARE". Those are a
    # supplier's inventory categories; the clinic already had better ones.
    class_id = request.args.get("class_id", type=int)
    if class_id:
        query = query.filter(Drug.class_id == class_id)
    # With a count each, because a category name alone does not say whether
    # anything is behind it. A class holding nothing here is not offered: the
    # register has no antineoplastics shelf for a children's clinic to browse.
    from sqlalchemy import func
    from app.models import DrugClass
    counted = dict(db.session.query(Drug.class_id, func.count(Drug.id))
                   .filter(Drug.class_id.isnot(None))
                   .group_by(Drug.class_id).all())
    classes = [c for c in DrugClass.query.filter_by(is_active=True)
               .order_by(DrugClass.sort_order, DrugClass.name_ar).all()
               if counted.get(c.id)]
    pagination = paginate(query.order_by(Drug.trade_name))
    return render_template("prescriptions/drugs.html", drugs=pagination.items,
                           pagination=pagination, forms=DRUG_FORMS, q=q,
                           classes=classes, counts=counted,
                           class_id=class_id, qa_waiting=_dq_waiting())


@prescriptions_bp.route("/drugs/milk-protein-review")
@medical_settings_required
def milk_protein_review():
    """«أدوية محتاجة مراجعة بروتين اللبن» (the owner, 10 Dec 2026): products
    prescribed to a child with cow's milk protein allergy whose milk protein
    mark is still empty — read once by the pharmacist or the manager, then
    marked in the guide (``utils/excipients.review_list``)."""
    from app.utils import excipients
    return render_template("prescriptions/milk_protein_review.html",
                           rows=excipients.review_list())


@prescriptions_bp.route("/drugs/new", methods=["POST"])
@medical_settings_required
def drug_new():
    trade = (request.form.get("trade_name") or "").strip()
    if not trade:
        flash(t("common.required") + ": " + t("rx.trade_name"), "danger")
        return redirect(url_for("prescriptions.drugs"))
    db.session.add(Drug(
        trade_name=trade,
        generic_name=(request.form.get("generic_name") or "").strip() or None,
        form=(request.form.get("form") or "").strip() or None,
        strength=(request.form.get("strength") or "").strip() or None,
        default_dose=(request.form.get("default_dose") or "").strip() or None,
        default_frequency=(request.form.get("default_frequency") or "").strip() or None,
        default_instructions=(request.form.get("default_instructions") or "").strip() or None,
        max_daily_dose=(request.form.get("max_daily_dose") or "").strip() or None,
        dose_per_kg=request.form.get("dose_per_kg", type=float),
        max_per_kg=request.form.get("max_per_kg", type=float),
        conc_mg_per_ml=request.form.get("conc_mg_per_ml", type=float),
    ))
    db.session.commit()
    flash(t("rx.drug_added"), "success")
    return redirect(url_for("prescriptions.drugs"))


@prescriptions_bp.route("/drugs/<int:drug_id>/edit", methods=["POST"])
@medical_settings_required
def drug_edit(drug_id):
    d = db.get_or_404(Drug, drug_id)
    d.trade_name = (request.form.get("trade_name") or d.trade_name).strip()
    d.generic_name = (request.form.get("generic_name") or "").strip() or None
    d.form = (request.form.get("form") or "").strip() or None
    d.strength = (request.form.get("strength") or "").strip() or None
    d.default_dose = (request.form.get("default_dose") or "").strip() or None
    d.default_frequency = (request.form.get("default_frequency") or "").strip() or None
    d.default_instructions = (request.form.get("default_instructions") or "").strip() or None
    d.max_daily_dose = (request.form.get("max_daily_dose") or "").strip() or None
    d.dose_per_kg = request.form.get("dose_per_kg", type=float)
    d.max_per_kg = request.form.get("max_per_kg", type=float)
    d.conc_mg_per_ml = request.form.get("conc_mg_per_ml", type=float)
    d.is_active = bool(request.form.get("is_active"))
    # Lactose and gluten (2 Dec): only with the source they were read from.
    from app.utils import excipients
    marks, source, error = excipients.clean(request.form)
    if error:
        db.session.rollback()
        flash(t("rx.excipient_needs_source"), "danger")
        return redirect(url_for("prescriptions.drugs", q=d.trade_name))
    d.lactose, d.gluten, d.milk_protein = marks["lactose"], marks["gluten"], marks["milk_protein"]
    d.lactose_source, d.maker_verified = marks["lactose_source"], marks["maker_verified"]
    d.excipient_source = source if any(marks[k] for k in excipients.KINDS) else None
    # The clinic's «potent topical steroid» mark (9 Dec): read by the
    # dermatology alert, and nothing else.
    d.potent_topical_steroid = bool(request.form.get("potent_topical_steroid"))
    db.session.commit()
    flash(t("rx.drug_updated"), "success")
    return redirect(url_for("prescriptions.drugs"))


@prescriptions_bp.route("/drugs/<int:drug_id>/delete", methods=["POST"])
@medical_settings_required
def drug_delete(drug_id):
    d = db.get_or_404(Drug, drug_id)
    db.session.delete(d)
    db.session.commit()
    flash(t("rx.drug_deleted"), "info")
    return redirect(url_for("prescriptions.drugs"))


def _search_age_months():
    """The age of the child the search is being run for, when we know it.

    Passed as ``patient_id`` by the screen doing the asking. Absent is a real
    answer — a search with no patient behind it ranks on the text alone, which
    is exactly what it did before.
    """
    from app.models import Patient
    from app.utils.dosing import age_months_of

    patient_id = request.args.get("patient_id", type=int)
    if not patient_id:
        return None
    patient = db.session.get(Patient, patient_id)
    return age_months_of(patient) if patient is not None else None


@prescriptions_bp.route("/drugs/search")
@module_required(MODULE)
def drug_search():
    """Autocomplete for the prescription writer (trade + generic).

    Shares :func:`app.utils.drug_search.search_drugs` with the visit room.
    They used to be two hand-written queries with two different payloads, and
    this one was missing ``strength`` — which the template printed anyway, so
    every row read "() paracetamol".
    """
    from app.utils.drug_search import search_drugs

    return jsonify(search_drugs(request.args.get("q"),
                                age_months=_search_age_months(),
                                lang=getattr(g, "lang", "ar")))


@prescriptions_bp.route("/ai-dose", methods=["POST"])
@module_required(MODULE)
def ai_dose():
    """The assistant's dose **beside** the reference's own, never instead of it.

    Sends only the drug name, the child's weight/age and the diagnosis — no
    patient identifiers. The doctor always verifies before prescribing.

    This used to answer alone: the reply went straight into the dose, the
    frequency and the duration, and the reference sitting on the same screen —
    with a citation on every figure — was never consulted. The one thing worth
    having from a model here is the moment it says something the reference does
    not, and overwriting was the one behaviour that guaranteed nobody saw it.

    So both answers come back with their sources and the screen fills nothing.
    The verdict is computed against the reference's own **band**, not a point,
    so a model saying 13 mg/kg where the reference says 10–15 is not reported
    as a conflict — and a model over the hard maximum is reported as its own
    kind of answer, not as merely "different".
    """
    import json as _json

    from app.utils import ai as ai_utils

    if not ai_utils.is_ready():
        return jsonify({"ok": False, "error": "ai_not_ready"}), 400
    data = request.get_json(silent=True) or {}
    drug = (data.get("drug") or "").strip()
    if not drug:
        return jsonify({"ok": False, "error": "no_drug"}), 400
    weight = (str(data.get("weight") or "")).strip()
    age = (data.get("age") or "").strip()
    diagnosis = (data.get("diagnosis") or "").strip()

    system = (
        "You are a paediatric clinical pharmacology assistant. Given a drug, a "
        "child's weight/age and the diagnosis, suggest a typical paediatric dose. "
        "Be conservative and respect maximum doses. Respond ONLY with compact "
        'JSON: {"dose": "...", "frequency": "...", "duration": "...", "note": "..."}. '
        "Keep values short; put cautions in note. The treating doctor verifies."
    )
    prompt = (f"Drug: {drug}\nWeight: {weight or '—'} kg\nAge: {age or '—'}\n"
              f"Diagnosis: {diagnosis or '—'}")
    result = ai_utils.chat([{"role": "user", "content": prompt}], system=system,
                           feature="rx_review")
    if not result.get("ok"):
        return jsonify(ai_utils.as_json(result)), 502

    text = (result.get("text") or "").strip()
    parsed = None
    try:  # tolerate code fences / surrounding prose
        start, end = text.find("{"), text.rfind("}")
        if start >= 0 and end > start:
            parsed = _json.loads(text[start:end + 1])
    except (ValueError, TypeError):
        parsed = None
    from app.utils.rx_ai import compare, reference_dose

    row = None
    drug_id = data.get("drug_id")
    if drug_id:
        row = db.session.get(Drug, drug_id)
    band = reference_dose(row, weight) if row is not None else None

    if isinstance(parsed, dict):
        suggested = parsed.get("dose", "")
        verdict, mg = compare(band, suggested)
        return jsonify({"ok": True, "dose": suggested,
                        "frequency": parsed.get("frequency", ""),
                        "duration": parsed.get("duration", ""),
                        "note": parsed.get("note", ""),
                        "reference": band, "verdict": verdict,
                        "suggested_mg": mg})
    verdict, mg = compare(band, text)
    return jsonify({"ok": True, "note": text, "reference": band,
                    "verdict": verdict, "suggested_mg": mg})


@prescriptions_bp.route("/drugs/ask", methods=["POST"])
@module_required(MODULE)
def drug_ask():
    """Find a drug from a sentence, when the doctor does not have the name.

    *"الشراب بتاع الحرارة للرضيع"* is a perfectly clear request and matches no
    row in any catalogue, because catalogues are indexed by the one thing the
    person asking does not have. This is the job a language model is genuinely
    good at and the search box genuinely cannot do.

    **The model picks the search word. The catalogue picks the answer.** It is
    asked for ingredient names and nothing else, and every row that comes back
    is one of ours, found by the same :func:`search_drugs` every other screen
    uses. So the assistant cannot name a product this clinic does not have, at
    a strength nobody printed — which is the whole failure mode of asking a
    model "what should I prescribe".

    It is a search, not a suggestion: it answers "which box did you mean",
    never "which drug does this child need".
    """
    import json as _json

    from app.utils import ai as ai_utils
    from app.utils.drug_search import search_drugs

    if not ai_utils.is_ready():
        return jsonify({"ok": False, "error": "ai_not_ready"}), 400
    phrase = (request.get_json(silent=True) or {}).get("q") or ""
    phrase = phrase.strip()
    if not phrase:
        return jsonify({"ok": False, "error": "no_query"}), 400

    system = (
        "You turn a clinician's description of a medicine into search terms "
        "for a drug catalogue. Reply ONLY with compact JSON: "
        '{"terms": ["...", "..."], "why": "..."}. '
        "Each term is a single active-ingredient name (English generic name, "
        "or its common Arabic name) — never a brand, never a dose, never a "
        "sentence. At most four terms, best first. If the description names no "
        "medicine, return an empty list."
    )
    result = ai_utils.chat([{"role": "user", "content": phrase}], system=system,
                           feature="rx_find")
    if not result.get("ok"):
        return jsonify(ai_utils.as_json(result)), 502

    text = (result.get("text") or "").strip()
    terms, why = [], ""
    try:
        start, end = text.find("{"), text.rfind("}")
        parsed = _json.loads(text[start:end + 1]) if start >= 0 and end > start else None
    except (ValueError, TypeError):
        parsed = None
    if isinstance(parsed, dict):
        terms = [str(x).strip() for x in (parsed.get("terms") or [])
                 if str(x).strip()][:4]
        why = str(parsed.get("why") or "")

    age_months = _search_age_months()
    rows, seen = [], set()
    for term in terms:
        for row in search_drugs(term, age_months=age_months,
                               lang=getattr(g, "lang", "ar"), limit=6):
            key = (row.get("id"), row.get("generic_id"), row.get("name"))
            if key in seen:
                continue
            seen.add(key)
            rows.append(dict(row, matched=term))
    return jsonify({"ok": True, "terms": terms, "why": why,
                    "results": rows[:15]})


# ------------------------------------------ not in the guide (ب-١٤) ------
def _dq_waiting():
    from app.utils import drug_quickadd as dq
    return dq.waiting_count()


def _dq_may_add():
    from app.utils import drug_quickadd as dq
    return dq.may_add(current_user)


@prescriptions_bp.route("/drugs/near")
@module_required(MODULE)
def drug_near():
    """«يمكن قصدك»: names in the guide close in spelling to what was typed."""
    from app.utils import drug_quickadd as dq
    from app.utils.drug_search import _as_dict

    lang = getattr(g, "lang", "ar")
    return jsonify([_as_dict(d, lang) for d in dq.near(request.args.get("q"))])


@prescriptions_bp.route("/drugs/lookup", methods=["POST"])
@module_required(MODULE)
def drug_lookup():
    """«🔎 هات بياناته»: a proposal for the fields, each with its page. Saves
    nothing."""
    from app.utils import drug_quickadd as dq

    if not dq.may_add(current_user):
        return jsonify({"ok": False, "error": "not_allowed"}), 403
    out = dq.lookup((request.get_json(silent=True) or {}).get("q"))
    return jsonify(out), (200 if out.get("ok") else 400)


@prescriptions_bp.route("/drugs/quick-add", methods=["POST"])
@module_required(MODULE)
def drug_quick_add():
    """«ضيفه للدليل» from the prescription line: the product joins the guide
    marked «محتاج مراجعة», and comes back as a search row for the line."""
    from app.utils import drug_quickadd as dq
    from app.utils.drug_search import _as_dict

    if not dq.may_add(current_user):
        return jsonify({"ok": False, "error": "not_allowed"}), 403
    drug, error = dq.add(request.get_json(silent=True) or {}, current_user)
    if error:
        return jsonify({"ok": False, "error": error}), 400
    db.session.commit()
    return jsonify({"ok": True, "drug": _as_dict(drug, getattr(g, "lang", "ar"))})


@prescriptions_bp.route("/drugs/to-review", methods=["GET", "POST"])
@login_required
def drugs_to_review():
    """Products added from a prescription, waiting for the pharmacist or the
    manager — and, for the manager, who may add them."""
    from app.models import Drug, Setting
    from app.utils import drug_quickadd as dq

    if not dq.may_review(current_user):
        abort(403)
    if request.method == "POST":
        is_admin = current_user.role == "admin" or current_user.is_owner
        if request.form.get("action") == "who" and is_admin:
            mode = request.form.get("who")
            if mode in dq.WHO and mode != dq.who():
                Setting.set(dq.KEY, mode)
                ActivityLog.record("drug.quick_add_who", user_id=current_user.id, entity="setting",
                                   detail=mode, ip_address=client_ip())
            db.session.commit()
            flash(t("rx.qa_saved"), "success")
        elif request.form.get("action") == "reviewed":
            d = db.get_or_404(Drug, request.form.get("drug_id", type=int))
            dq.review(d, current_user)
            db.session.commit()
            flash(t("rx.qa_reviewed"), "success")
        return redirect(url_for("prescriptions.drugs_to_review"))
    rows = (Drug.query.filter(Drug.needs_review.is_(True))
            .order_by(Drug.created_at.desc()).all())
    sources = {}
    import json as _json
    for d in rows:
        try:
            sources[d.id] = _json.loads(d.details_source or "{}")
        except ValueError:
            sources[d.id] = {}
    return render_template("prescriptions/drugs_to_review.html", rows=rows, sources=sources,
                           who=dq.who(), modes=dq.WHO)


@prescriptions_bp.route("/investigations/search")
@module_required(MODULE)
def investigation_search():
    """Autocomplete for lab tests / imaging when writing a prescription."""
    q = (request.args.get("q") or "").strip()
    kind = (request.args.get("kind") or "").strip()
    if len(q) < 1:
        return jsonify([])
    like = f"%{q}%"
    query = Investigation.query.filter(Investigation.is_active.is_(True)).filter(
        or_(Investigation.name_ar.ilike(like), Investigation.name_en.ilike(like))
    )
    if kind in INVESTIGATION_KINDS:
        query = query.filter(Investigation.kind == kind)
    rows = query.order_by(Investigation.name_ar).limit(15).all()
    # **Does this clinic do it here?** — carried with the pick so the screen
    # can mark the order before anybody is asked.
    return jsonify([{
        "id": x.id, "name": x.display_name(), "kind": x.kind,
        "category": x.category or "", "in_house": x.in_house is not False,
    } for x in rows])


# ----------------------------------------------------- writing -------------
def _stage(value):
    """Validate the diagnosis stage, or leave it unsaid.

    Unsaid is a real answer: plenty of prescriptions carry a diagnosis nobody
    wants to grade, and inventing "final" for them would put a certainty on
    paper that the doctor never claimed.
    """
    value = (value or "").strip()
    return value if value in Prescription.DIAGNOSIS_STAGES else None


@prescriptions_bp.route("/new", methods=["GET", "POST"])
@module_required(MODULE)
def new():
    if request.method == "POST":
        patient = db.session.get(Patient, request.form.get("patient_id", type=int))
        if patient is None:
            flash(t("rx.need_patient"), "danger")
            return redirect(url_for("prescriptions.new"))

        rx = Prescription(
            patient_id=patient.id,
            doctor_id=request.form.get("doctor_id", type=int) or (
                current_user.id if current_user.role == "doctor" else None),
            visit_id=request.form.get("visit_id", type=int) or None,
            diagnosis=(request.form.get("diagnosis") or "").strip() or None,
            diagnosis_code=(request.form.get("diagnosis_code") or "").strip() or None,
            diagnosis_stage=_stage(request.form.get("diagnosis_stage")),
            complaint=(request.form.get("complaint") or "").strip() or None,
            notes=(request.form.get("notes") or "").strip() or None,
            created_by=current_user.id,
        )
        db.session.add(rx)
        db.session.flush()

        drug_ids = request.form.getlist("item_drug_id")
        names = request.form.getlist("item_name")
        doses = request.form.getlist("item_dose")
        freqs = request.form.getlist("item_frequency")
        durs = request.form.getlist("item_duration")
        instrs = request.form.getlist("item_instructions")
        prn_reasons = request.form.getlist("item_prn_reason")
        prn_hours = request.form.getlist("item_prn_hours")
        prn_most = request.form.getlist("item_prn_max")
        # Ticked boxes only report the rows that are on, so the set of indices
        # is what says which lines print — an absent value means "off", and
        # that has to be a deliberate press rather than a default.
        off = {i for i in request.form.getlist("item_hidden", type=int)}
        used_ids, count = [], 0
        for i in range(len(names)):
            name = (names[i] or "").strip()
            if not name:
                continue
            did = None
            try:
                did = int(drug_ids[i]) if i < len(drug_ids) and drug_ids[i] else None
            except (ValueError, TypeError):
                did = None
            # Shorthand is expanded here as well as in the browser, so a
            # prescription reads the same however it was written — including
            # from a screen that never ran the JavaScript.
            written = expand_line({
                "dose": (doses[i].strip() if i < len(doses) else ""),
                "frequency": (freqs[i].strip() if i < len(freqs) else ""),
                "duration": (durs[i].strip() if i < len(durs) else ""),
            })
            # `MMS.11` (هـ): the form, strength and route off the drug that
            # was picked — nothing typed — and the "when needed" boxes only
            # when the line is one.
            drug = db.session.get(Drug, did) if did else None
            rx.items.append(PrescriptionItem(
                drug_id=did, drug_name=name,
                dose=written["dose"] or None,
                frequency=written["frequency"] or None,
                duration=written["duration"] or None,
                instructions=(instrs[i].strip() if i < len(instrs) else "") or None,
                printed=i not in off,
                **rx_complete.snapshot(drug),
                **rx_complete.prn_fields(
                    written["frequency"],
                    prn_reasons[i] if i < len(prn_reasons) else None,
                    prn_hours[i] if i < len(prn_hours) else None,
                    prn_most[i] if i < len(prn_most) else None),
            ))
            used_ids.append(did)
            count += 1

        # Investigations: lab tests + imaging (parallel arrays).
        inv_ids = request.form.getlist("inv_id")
        inv_kinds = request.form.getlist("inv_kind")
        inv_names = request.form.getlist("inv_name")
        inv_notes = request.form.getlist("inv_notes")
        inv_sides = request.form.getlist("inv_side")
        inv_outside = request.form.getlist("inv_outside")
        inv_count = 0
        for i in range(len(inv_names)):
            name = (inv_names[i] or "").strip()
            if not name:
                continue
            kind = inv_kinds[i] if i < len(inv_kinds) else "lab"
            # The catalogue's own list — see `add_investigation` in the
            # visits blueprint for what a hard-coded pair did to the third
            # kind the moment it existed.
            if kind not in INVESTIGATION_KINDS:
                kind = "lab"
            iid = None
            try:
                iid = int(inv_ids[i]) if i < len(inv_ids) and inv_ids[i] else None
            except (ValueError, TypeError):
                iid = None
            inv_obj = db.session.get(Investigation, iid) if iid else None
            outside = (inv_outside[i] == "1") if i < len(inv_outside) else False
            rx.investigations.append(PrescriptionInvestigation(
                investigation_id=iid, kind=kind, name=name,
                name_en=(inv_obj.name_en if inv_obj else None),
                notes=(inv_notes[i].strip() if i < len(inv_notes) else "") or None,
                done_outside=outside,
                laterality=_side_for(kind, inv_sides[i] if i < len(inv_sides)
                                     else None),
            ))
            inv_count += 1

        if count == 0 and inv_count == 0:
            db.session.rollback()
            flash(t("rx.need_item"), "warning")
            return redirect(url_for("prescriptions.new", patient_id=patient.id))

        ActivityLog.record("rx.create", user_id=current_user.id, entity="prescription",
                           detail=patient.patient_number, ip_address=client_ip())
        db.session.commit()
        if interaction_warnings(used_ids):
            flash(t("rx.interaction_flash"), "warning")
        return redirect(url_for("prescriptions.view", rx_id=rx.id))

    from app.utils import ai as ai_utils

    pid = request.args.get("patient_id", type=int)
    patient = db.session.get(Patient, pid) if pid else None
    # Pre-fill support when opened from inside a visit ("write prescription"):
    # patient + doctor + weight + the visit's final diagnosis carry over so the
    # doctor doesn't re-enter what they already recorded.
    visit_id = request.args.get("visit_id", type=int)
    prefill = {
        "visit_id": visit_id,
        "doctor_id": request.args.get("doctor_id", type=int),
        "weight": request.args.get("weight", type=float),
        "diagnosis": (request.args.get("diagnosis") or "").strip(),
        "diagnosis_code": (request.args.get("diagnosis_code") or "").strip(),
    }
    # Investigations the doctor already ordered in this visit carry over to the
    # prescription so labs/imaging asked for in the exam actually print on it.
    prefill_invs = []
    if visit_id:
        from app.models import VisitInvestigation
        lang = getattr(g, "lang", "ar")
        for vi in (VisitInvestigation.query.filter_by(visit_id=visit_id)
                   .order_by(VisitInvestigation.created_at).all()):
            prefill_invs.append({
                "id": vi.investigation_id or "",
                "kind": vi.kind or "lab",
                "name": vi.display_name(lang),
                "notes": vi.request_notes or "",
                # `ICD.17` (هـ) — الناحية اللي اتقالت في الزيارة بتتنقل
                # للورقة، علشان مركز الأشعة يقراها من غير ما يسأل.
                "side": vi.laterality or "",
                # Carried so the paper says where it is going. The family
                # walks out holding this sheet, and «بره العيادة» beside a
                # line is the difference between a request they take
                # somewhere and one they bring back here.
                "outside": bool(vi.done_outside),
            })
    # Medicines the doctor already wrote in the visit carry over too, so what
    # was decided in the room is what prints (same idea as the investigations).
    prefill_meds = []
    visit_rx = []
    if visit_id:
        from app.models import VisitMedication

        # What this visit already printed. Carrying a medicine over twice is
        # how a patient ends up with two prescriptions for the same drug, so
        # anything already on a prescription for this visit is left out and
        # the existing prescription is linked instead.
        visit_rx = (Prescription.query.filter_by(visit_id=visit_id)
                    .order_by(Prescription.id.desc()).all())
        already = {(" ".join((it.drug_name or "").split())).lower()
                   for rx in visit_rx for it in rx.items}
        for m in (VisitMedication.query.filter_by(visit_id=visit_id)
                  .order_by(VisitMedication.id).all()):
            if (" ".join((m.name or "").split())).lower() in already:
                continue
            prefill_meds.append({
                "drug_id": m.drug_id or "",
                "name": m.name,
                "dose": m.dose or "",
                "frequency": m.frequency or "",
                "duration": m.duration or "",
                "instructions": m.instructions or "",
            })
        if visit_rx and not prefill_meds:
            flash(t("rx.visit_meds_all_prescribed"), "info")
    # «Repeat the last prescription» for a long-term problem
    # (DOCTOR_EASE_PLAN.md ب-١/ب-٢): the old lines come in to be reviewed,
    # each with its weight rule so the dose is worked out again on today's
    # weight by the screen's own code. Only this patient's prescription.
    from app.utils import rx_repeat

    rx_weight = rx_repeat.weight_info(patient)
    repeat_rx = rx_repeat.repeatable(request.args.get("repeat", type=int), patient)
    if repeat_rx is not None:
        have = {(" ".join((m["name"] or "").split())).lower() for m in prefill_meds}
        for line in rx_repeat.lines(repeat_rx):
            if (" ".join((line["name"] or "").split())).lower() not in have:
                prefill_meds.append(line)
        if not prefill["diagnosis"]:
            prefill["diagnosis"] = repeat_rx.diagnosis or ""
            prefill["diagnosis_code"] = repeat_rx.diagnosis_code or ""
        # Today's weight when the file has a recent one; an old one is shown
        # beside the box and used only if the doctor presses for it.
        if prefill["weight"] is None and rx_weight and not rx_weight["stale"]:
            prefill["weight"] = rx_weight["kg"]
    # Medication reconciliation: the patient's recent meds to review while
    # prescribing (continue / stop / modify).
    recent_meds = []
    if patient is not None:
        from app.utils.meds import recent_medications
        recent_meds = recent_medications(patient.id)
    return render_template(
        "prescriptions/new.html", patient=patient, prefill=prefill,
        prefill_invs=prefill_invs, prefill_meds=prefill_meds,
        sides=_SIDES,
        prn_text=rx_complete.PRN_TEXT, prn_reasons=rx_complete.past_reasons(),
        visit_rx=visit_rx, recent_meds=recent_meds,
        presets=visible_presets(), frequencies=FREQUENCIES,
        # Opened from a ready visit (DOCTOR_EASE_PLAN.md ب-١): its ready
        # prescription is applied on load, by the same code as a press on it
        # — the doses worked out for this child, never stored with it.
        auto_preset=_auto_preset(request.args.get("preset", type=int)),
        repeat_rx=repeat_rx, rx_weight=rx_weight,
        repeat_offers=rx_repeat.offers(patient, getattr(g, "lang", "ar")),
        # «مش في الدليل؟ ضيفه» (ب-١٤), for whoever the clinic lets add.
        quick_add=_dq_may_add(), drug_forms=DRUG_FORMS,
        # The doctor the field starts on: the one the visit carried over,
        # else the signed-in user when they see patients. Both the patient
        # list and the doctor list used to be sent whole and picked from a
        # dropdown; both are searches now.
        rx_doctor=(db.session.get(User, prefill["doctor_id"])
                   if prefill["doctor_id"]
                   else (current_user if current_user.is_practitioner else None)),
        ai_ready=ai_utils.is_ready(),
    )


def _rx_referrals(rx):
    """«Referred to Dr. … — specialty» lines the doctor chose to put on this
    visit's prescription (DOCTOR_EASE_PLAN.md ب-٨). Never raises."""
    from app.utils import referrals

    try:
        lang = getattr(g, "lang", "ar")
        return [referrals.doctor_line(r, lang) for r in referrals.on_paper(rx.visit_id)]
    except Exception:  # noqa: BLE001 — one line never stops a prescription printing
        return []


def _next_appt(rx):
    """The follow-up already booked for this patient, or ``None``.

    Never raises: this is one line on a page whose job is to print, and a
    prescription that will not render because of a booking is a worse outcome
    than a prescription without the booking on it.
    """
    from app.utils.appointments import next_booked

    try:
        return next_booked(rx.patient_id, on_or_after=rx.rx_date)
    except Exception:  # noqa: BLE001 - printing must never break on a booking
        return None


def resolve_template(doctor, override_id=None):
    """Pick the print template: explicit override → doctor's → default → built-in."""
    if override_id:
        tpl = db.session.get(RxPrintTemplate, override_id)
        if tpl:
            return tpl
    if doctor is not None and doctor.rx_template_id:
        tpl = db.session.get(RxPrintTemplate, doctor.rx_template_id)
        if tpl:
            return tpl
    tpl = RxPrintTemplate.query.filter_by(is_default=True).first()
    return tpl or RxPrintTemplate.default_instance()


@prescriptions_bp.route("/<int:rx_id>")
@module_required(MODULE)
def view(rx_id):
    from flask import g as _g

    from app.utils.vaccines import visit_given_summary

    rx = db.get_or_404(Prescription, rx_id)
    warnings = interaction_warnings([it.drug_id for it in rx.items])
    tpl = resolve_template(rx.doctor, request.args.get("template", type=int))
    # The copy that leaves the building has to stand on its own.
    #
    # A "preprinted" template deliberately omits the letterhead, because the
    # paper it prints on already carries it. Send that same layout as a PDF and
    # the family receives a page with no clinic name, no doctor, no licence and
    # no stamp — which is not a prescription, it is a list of drug names. A
    # pharmacy is right to refuse it.
    #
    # So the digital copy is always rendered from a complete white template,
    # whatever the clinic prints on. This is not the doctor's choice to make:
    # the choice is about paper, and there is no paper here.
    digital = request.args.get("digital") == "1"
    if digital:
        tpl = RxPrintTemplate.default_instance()
    # Vaccinations administered in this visit (or on the rx date) print on the
    # prescription with dose X/N and the expected date of the next dose.
    try:
        on_date = rx.visit.visit_date if rx.visit else rx.rx_date
        rx_vaccines = visit_given_summary(rx.patient, on_date,
                                          getattr(_g, "lang", "ar"))
    except Exception:  # noqa: BLE001 - printing must never break on plan maths
        rx_vaccines = []
    # `MMS.11` (ز): what a line written today still lacks, said on the screen
    # and never on the paper. Only today's — a line from last year that
    # nobody can now go back and complete is a notice nobody can act on.
    from app.utils.clock import local_date, local_today

    gaps = (rx_complete.incomplete(rx)
            if rx.created_at and local_date(rx.created_at) == local_today() else [])
    from app.utils import glasses as _glasses

    from app.utils import parents_outside as _po
    from app.utils import parents_pages as _pp

    rx_parents = _pp.page_for(rx.patient, "rx", rx.id) if rx.patient else None
    rx_parents = rx_parents if (rx_parents is not None and rx_parents.live
                                and _po.configured()) else None
    return render_template("prescriptions/view.html", rx=rx, warnings=warnings,
                           rx_parents=rx_parents, parents_configured=_po.configured(),
                           gaps=gaps, rx_glasses=_glasses.for_rx(rx),
                           tpl=tpl, rx_vaccines=rx_vaccines, digital=digital,
                           next_appt=_next_appt(rx), rx_referrals=_rx_referrals(rx),
                           templates=RxPrintTemplate.query.order_by(RxPrintTemplate.name).all())


# ----------------------------------------------------- print templates -----
def _my_template_or_404(tpl_id):
    """A template this user is allowed to change, or a refusal.

    403 rather than 404: the template exists and the answer is "not yours",
    and a 404 here would send a doctor hunting for a broken link.
    """
    tpl = db.get_or_404(RxPrintTemplate, tpl_id)
    if not tpl.editable_by(current_user):
        abort(403, description=t("auth.no_permission"))
    return tpl


@prescriptions_bp.route("/templates")
@module_required(MODULE)
def templates():
    """The clinic's print layouts, and — for a doctor — their own.

    A doctor could already *choose* which template their prescriptions print
    with, from their profile, and could not change a single thing about it:
    every route here was admin-only. Reported as "I gave the doctor the
    settings screen so he could set up his own prescription" — which is a lot
    of screen to hand somebody to reach one form, and it did not work anyway
    because the settings routes check `is_admin` rather than the module.

    So the screen opens for whoever prescribes, and shows what they may
    change. An admin sees every template; a doctor sees the clinic's (to read
    and to pick) and their own (to edit).
    """
    rows = RxPrintTemplate.query.order_by(RxPrintTemplate.name).all()
    if not current_user.is_admin:
        rows = [t_ for t_ in rows
                if t_.doctor_id in (None, current_user.id)]
    return render_template("prescriptions/templates.html", templates=rows,
                           rx_blocks=RxPrintTemplate.BLOCKS)


@prescriptions_bp.route("/templates/<int:tpl_id>/test-print")
@module_required(MODULE)
def template_test_print(tpl_id):
    """The layout on real paper, before anybody commits to it.

    The whole question on pre-printed letterhead is whether the text lands
    under the printed header or across it, and nothing on a screen answers
    that — you put ink on the paper and look. The sample child is invented, so
    a clinic aiming its printer is not reprinting a real patient's weight,
    allergy and medicines onto sheet after sheet destined for the bin.

    It renders the same ``_paper.html`` a real prescription does. A separate,
    simpler mock-up would drift, and then the preview would agree with itself
    and disagree with the printer.
    """
    from app.utils.rx_testprint import sample, sample_appointment

    tpl = db.get_or_404(RxPrintTemplate, tpl_id)
    lang = getattr(g, "lang", "ar")
    return render_template("prescriptions/test_print.html",
                           rx=sample(_whose_paper(tpl), lang), tpl=tpl,
                           rx_vaccines=[], digital=False,
                           next_appt=sample_appointment(lang))


def _whose_paper(tpl):
    """The doctor this layout actually prints for — not whoever is looking.

    This screen is admin-only, so the person aiming the printer is almost
    never the doctor. It used to hand the sample ``current_user``, and an
    administrator has no signature, no stamp, no personal logo and no licence
    number — so a template named for a consultant previewed as a page with
    all four missing, and the obvious conclusion is that saving them did not
    work. It had; the preview was showing somebody else.

    Falls back to the viewer when no doctor is on this layout yet, which is
    the case the original code was written for and is still right: there is
    nobody else to show.
    """
    from app.models import User

    doctor = (User.query
              .filter(User.rx_template_id == tpl.id, User.is_active.is_(True))
              .order_by(User.id).first())
    return doctor or current_user


def _save_template(tpl):
    tpl.name = (request.form.get("name") or tpl.name or "قالب").strip()
    tpl.mode = "preprinted" if request.form.get("mode") == "preprinted" else "white"
    ls = request.form.get("logo_source")
    tpl.logo_source = ls if ls in ("clinic", "personal", "none") else "clinic"
    tpl.page_size = "A5" if request.form.get("page_size") == "A5" else "A4"
    tpl.font_size = request.form.get("font_size", type=int) or 14
    tpl.margin_mm = request.form.get("margin_mm", type=int) or 12
    for side in ("top", "right", "bottom", "left"):
        setattr(tpl, f"margin_{side}_mm", request.form.get(f"margin_{side}_mm", type=int))
    tpl.top_offset_mm = request.form.get("top_offset_mm", type=int) or 0
    for b in RxPrintTemplate.BOOLS:
        setattr(tpl, b, bool(request.form.get(b)))
    # The standing words and the order of the blocks. A form that does not
    # carry them (an older page still open in a tab) leaves them as they were.
    if "block_order" in request.form:
        order = RxPrintTemplate.clean_order(request.form.get("block_order"))
        tpl.block_order = None if order == RxPrintTemplate.BLOCKS else ",".join(order)
    for lang in ("ar", "en"):
        key = f"general_note_{lang}"
        if key in request.form:
            text = (request.form.get(key) or "").replace("\r\n", "\n").strip()
            setattr(tpl, key, text[:RxPrintTemplate.GENERAL_NOTE_MAX] or None)


@prescriptions_bp.route("/templates/new", methods=["POST"])
@module_required(MODULE)
def template_new():
    tpl = RxPrintTemplate()
    # A doctor's new template belongs to them; an admin builds the clinic's.
    if not current_user.is_admin:
        tpl.doctor_id = current_user.id
    _save_template(tpl)
    if not RxPrintTemplate.query.first():
        tpl.is_default = True
    db.session.add(tpl)
    db.session.commit()
    flash(t("rxtpl.added"), "success")
    return redirect(url_for("prescriptions.templates"))


@prescriptions_bp.route("/templates/<int:tpl_id>/edit", methods=["POST"])
@module_required(MODULE)
def template_edit(tpl_id):
    tpl = _my_template_or_404(tpl_id)
    _save_template(tpl)
    db.session.commit()
    flash(t("rxtpl.updated"), "success")
    return redirect(url_for("prescriptions.templates"))


@prescriptions_bp.route("/templates/<int:tpl_id>/default", methods=["POST"])
@admin_required
def template_default(tpl_id):
    tpl = db.get_or_404(RxPrintTemplate, tpl_id)
    RxPrintTemplate.query.update({RxPrintTemplate.is_default: False})
    tpl.is_default = True
    db.session.commit()
    flash(t("rxtpl.default_set"), "success")
    return redirect(url_for("prescriptions.templates"))


@prescriptions_bp.route("/templates/<int:tpl_id>/delete", methods=["POST"])
@module_required(MODULE)
def template_delete(tpl_id):
    tpl = _my_template_or_404(tpl_id)
    db.session.delete(tpl)
    db.session.commit()
    flash(t("rxtpl.deleted"), "info")
    return redirect(url_for("prescriptions.templates"))


@prescriptions_bp.route("/<int:rx_id>/delete", methods=["POST"])
@module_required(MODULE)
def delete(rx_id):
    rx = db.get_or_404(Prescription, rx_id)
    pid = rx.patient_id
    db.session.delete(rx)
    db.session.commit()
    flash(t("rx.deleted"), "info")
    return redirect(url_for("patients.view", patient_id=pid))


@prescriptions_bp.route("/patient-search")
@module_required(MODULE)
def patient_search():
    """JSON: find a patient to write a prescription for.

    Replaces a dropdown that was capped at 500 names sorted alphabetically. On
    a clinic with a few hundred files nobody noticed; on one with thousands
    the list simply stopped somewhere in the middle of the alphabet, and a
    doctor looking for a child whose name began with a later letter concluded
    the patient was not in the program. Searching has no such edge.
    """
    from flask import jsonify
    from sqlalchemy.orm import selectinload

    from app.models import Family as _F
    from app.utils import patient_basics as basics
    from app.utils.patients import apply_patient_search

    q = (request.args.get("q") or "").strip()
    if len(q) < 2:
        return jsonify([])
    rows = (apply_patient_search(
        Patient.query.filter(Patient.is_active.is_(True)), q)
        .options(selectinload(Patient.family).selectinload(_F.parents))
        .order_by(Patient.full_name).limit(20).all())
    lang = getattr(g, "lang", "ar")
    # A bare array, because that is what the shared picker widget consumes —
    # every other search on these screens answers the same way.
    wanted = basics.required()
    return jsonify([
        {"id": p.id, "name": p.display_name(lang), "number": p.patient_number,
         "dob": p.date_of_birth.isoformat() if p.date_of_birth else "",
         "missing": basics.missing(p, keys=wanted),
         "hint": _patient_hint(p, lang)}
        for p in rows])


@prescriptions_bp.route("/doctor-search")
@module_required(MODULE)
def doctor_search():
    """JSON: the doctors a prescription can be written for.

    A doctor signing in gets their own name, settled, and no list at all — a
    picker that lets one doctor put another's name on a signed prescription is
    a picker that will eventually be used that way by accident. This answers
    the other case: an administrator or the front desk writing one on a
    doctor's behalf, who has to be able to say which doctor.

    An empty query returns everybody, because a clinic has a handful of
    doctors and making somebody guess the first two letters of a list that
    short is not searching, it is a hurdle.
    """
    from flask import jsonify

    q = (request.args.get("q") or "").strip()
    rows = User.query.filter(User.is_active.is_(True),
                             db.or_(User.role == "doctor",
                                    User.is_practitioner.is_(True)))
    if q:
        like = f"%{q}%"
        rows = rows.filter(db.or_(User.full_name.ilike(like),
                                  User.full_name_en.ilike(like),
                                  User.rx_display_name.ilike(like),
                                  User.username.ilike(like)))
    lang = getattr(g, "lang", "ar")
    return jsonify([
        {"id": u.id, "name": u.doctor_print_name(lang),
         "number": u.job_title or ""}
        for u in rows.order_by(User.full_name).limit(20).all()])


@prescriptions_bp.route("/copy/<token>")
def public_copy(token):
    """The prescription as the family opens it — no login, no staff screen.

    Reached from the link sent over WhatsApp. A picture would have been the
    obvious thing to send and cannot be made: rendering a page to a canvas
    through an SVG ``foreignObject`` taints the canvas in Chromium, which is
    what every clinic uses, so the browser refuses to export it. That is why
    the old "save as image" button silently did nothing.

    A link is the better answer anyway. It carries the letterhead, the stamp
    and the signature; it cannot be edited on the way; it is the clinic's own
    record rather than a photograph of it; and the pharmacy can reach the same
    verification code from it.
    """
    from app.utils.vaccines import visit_given_summary

    rx = Prescription.query.filter_by(share_token=token).first_or_404()
    tpl = RxPrintTemplate.default_instance()
    try:
        on_date = rx.visit.visit_date if rx.visit else rx.rx_date
        rx_vaccines = visit_given_summary(rx.patient, on_date,
                                          getattr(g, "lang", "ar"))
    except Exception:  # noqa: BLE001
        rx_vaccines = []
    from app.utils import glasses as _glasses

    return render_template("prescriptions/public.html", rx=rx, tpl=tpl, rx_glasses=_glasses.for_rx(rx),
                           rx_vaccines=rx_vaccines, digital=True,
                           next_appt=_next_appt(rx), rx_referrals=_rx_referrals(rx))


@prescriptions_bp.route("/<int:rx_id>/send", methods=["POST"])
@module_required(MODULE)
def send_copy(rx_id):
    """Send the family their copy of the prescription.

    What goes out is a **link** to the clinic's own page, not a picture. The
    obvious thing would have been to render the paper to an image in the
    browser and attach it; it cannot be done. Rasterising a page through an
    SVG ``foreignObject`` taints the canvas in Chromium — every clinic's
    browser — so the export throws, which is exactly why the old "save as
    image" button had been quietly falling back to the print dialogue.

    The link is the better document regardless: it carries the letterhead,
    the stamp and the signature whatever the clinic prints on, it cannot be
    edited between here and the pharmacy, and it is the clinic's record
    rather than a photograph of one.
    """
    rx = db.get_or_404(Prescription, rx_id)
    phone = rx.patient.contact_phone if rx.patient else None

    from app.models import Setting
    from app.utils import whatsapp as wa

    lang = getattr(g, "lang", "ar")
    link = url_for("prescriptions.public_copy",
                   token=rx.share_link_token(), _external=True)
    # PARENTS_ONLINE_PLAN.md أ-٣: once the parents' page outside is set up,
    # the family gets the prescription's own page there (opened with the
    # child's date of birth and their number) — the clinic's own address is
    # not reachable from outside. Anything failing falls back to the old link.
    outside = None
    from app.utils import parents_outside as _po
    from app.utils import parents_pages as _pp

    if _po.configured() and rx.patient is not None:
        try:
            outside = _pp.link(_pp.publish_rx(rx, current_user), "wa")
        except (_pp.NoNumber, _po.OutsideError) as exc:
            current_app.logger.info("rx parents page: %s", exc)
    if outside:
        link = outside
    body = wa.render(wa.template_body("rx_copy"), {
        "patient": rx.patient.display_name(lang) if rx.patient else "",
        "doctor": rx.doctor.doctor_print_name(lang) if rx.doctor else "",
        "clinic": Setting.get("clinic_name_ar") or Setting.get("clinic_name") or "",
        "link": link,
    })
    if outside:
        body += "\n" + t("parents_page.open_hint")
    log = wa.send(body, phone, patient_id=rx.patient_id, user_id=current_user.id,
                  template_type="rx_copy")
    ActivityLog.record("rx.send_copy", user_id=current_user.id,
                       entity="prescription", entity_id=rx.id,
                       ip_address=client_ip())
    db.session.commit()
    return render_template("messages/sent.html", log=log, appt=None,
                           back_url=url_for("prescriptions.view", rx_id=rx.id))


@prescriptions_bp.route("/<int:rx_id>/parents-page", methods=["POST"])
@module_required(MODULE)
def parents_page(rx_id):
    """The prescription's page on the parents' site (PARENTS_ONLINE_PLAN.md
    أ-٣): made when a person presses the button — then its code prints on
    the paper — and taken down with «اقفل». Nothing goes out on its own."""
    from app.utils import parents_outside as po
    from app.utils import parents_pages as pp

    rx = db.get_or_404(Prescription, rx_id)
    action = request.form.get("action", "")
    if not po.configured():
        flash(t("parents_online.not_configured"), "warning")
    else:
        try:
            if action == "publish":
                pp.publish_rx(rx, current_user, force=True)
                flash(t("parents_page.rx_published"), "success")
            elif action == "stop" and pp.stop(rx.patient, current_user, "rx", rx.id):
                flash(t("parents_page.stopped"), "success")
        except pp.NoNumber:
            flash(t("parents_page.no_number"), "warning")
        except po.OutsideError as exc:
            reason = str(exc).split(" ")[0].rstrip(":")
            known = ("key_mismatch", "no_answer", "upload_refused")
            flash(t(f"parents_online.err_{reason}" if reason in known
                    else "parents_online.err_other"), "danger")
            current_app.logger.info("rx parents page: %s", exc)
    return redirect(url_for("prescriptions.view", rx_id=rx.id))


@prescriptions_bp.route("/<int:rx_id>/parents-qr.svg")
@module_required(MODULE)
def parents_qr(rx_id):
    """The code printed on the paper: the prescription's page outside,
    marked as opened from the paper (``?s=qr-rx``)."""
    from flask import Response

    from app.utils import parents_pages as pp

    rx = db.get_or_404(Prescription, rx_id)
    page = pp.page_for(rx.patient, "rx", rx.id)
    url = pp.link(page, "qr-rx") if page is not None and page.live else None
    svg = _qr_svg(url) if url else None
    if svg is None:
        abort(404)
    return Response(svg, mimetype="image/svg+xml")


@prescriptions_bp.route("/<int:rx_id>/verify.svg")
def verify_qr(rx_id):
    """A QR the pharmacy can scan to check this prescription is real.

    The digital copy is the point. A signed, stamped PDF sent over WhatsApp is
    a document that can be forwarded, edited and re-used, and the family
    holding it has no way to prove otherwise. The printed page has never
    needed this — it is on the clinic's own paper — but the moment a copy
    leaves as a file, "is this genuine" becomes a question somebody has to be
    able to answer.

    Same approach as the vaccination certificate, deliberately: one habit for
    the clinic, one thing for a pharmacist to learn.
    """
    from flask import Response

    rx = db.get_or_404(Prescription, rx_id)
    # Where the code leads. On a copy the family is holding it must lead to
    # the same page they are holding — the pharmacist scanning it is checking
    # that this page came from the clinic, and the staff-only screen would
    # simply refuse them. No login here either: the picture is a QR of a URL
    # and carries nothing else.
    if rx.share_token:
        target = url_for("prescriptions.public_copy", token=rx.share_token,
                         _external=True)
    else:
        target = url_for("prescriptions.verify", rx_id=rx.id, _external=True)
    svg = _qr_svg(target)
    if svg is None:
        return Response("", mimetype="image/svg+xml")
    return Response(svg, mimetype="image/svg+xml")


@prescriptions_bp.route("/<int:rx_id>/verify")
@module_required(MODULE)
def verify(rx_id):
    """What the scanned code opens: what this prescription actually says.

    Read-only and deliberately thin — enough to check a forwarded file against
    the clinic's own record, and nothing a scan should be able to change.
    """
    rx = db.get_or_404(Prescription, rx_id)
    return render_template("prescriptions/verify.html", rx=rx)


def _qr_svg(url, scale=3):
    """An inline SVG QR for ``url``, or None when the library is missing."""
    import io

    try:
        import segno
    except ImportError:                 # pragma: no cover - segno is required
        return None
    buf = io.BytesIO()
    segno.make(url, error="m").save(buf, kind="svg", scale=scale, border=0)
    return buf.getvalue().decode("utf-8")


# ------------------------------------------------ the clinic's tests list ---
# «ما تخليها زي الادوية فى العيادة يضيف اسماء التحاليل لو ملقهاش». The list
# a doctor orders from is the clinic's, like its drugs: loaded once from the
# starter file, and from then on added to at the visit, and renamed, hidden
# or removed here. A clinic with the lab module has the lab's fuller list
# (`labs.tests`) as well; this one is for everybody.

@prescriptions_bp.route("/investigations")
@medical_settings_required
def investigations():
    from app.models import Investigation
    from app.models.prescription import INVESTIGATION_KINDS
    from app.utils.facility import module_enabled

    q = (request.args.get("q") or "").strip()
    kind = (request.args.get("kind") or "").strip()
    query = Investigation.query
    if q:
        like = f"%{q}%"
        query = query.filter(or_(Investigation.name_ar.ilike(like),
                                 Investigation.name_en.ilike(like),
                                 Investigation.code.ilike(like)))
    if kind in INVESTIGATION_KINDS:
        query = query.filter(Investigation.kind == kind)
    from sqlalchemy import case

    # Tests first, then scans, then the other studies — the order a doctor
    # thinks of them in, not the alphabet's.
    by_kind = case({k: i for i, k in enumerate(INVESTIGATION_KINDS)},
                   value=Investigation.kind, else_=len(INVESTIGATION_KINDS))
    pagination = paginate(query.order_by(Investigation.is_active.desc(),
                                         by_kind, Investigation.name_ar))
    return render_template("prescriptions/investigations.html",
                           rows=pagination.items, pagination=pagination,
                           q=q, kind=kind, kinds=INVESTIGATION_KINDS,
                           used=_investigations_in_use(
                               [r.id for r in pagination.items]),
                           has_lab=module_enabled("labs"))


def _investigations_in_use(ids):
    """The catalogue rows some order points at — those are hidden, never
    deleted: an order on a child's file keeps the test it was written for."""
    from app.models import PrescriptionInvestigation, VisitInvestigation

    if not ids:
        return set()
    used = {i for (i,) in db.session.query(VisitInvestigation.investigation_id)
            .filter(VisitInvestigation.investigation_id.in_(ids)).distinct()}
    used |= {i for (i,) in db.session.query(
        PrescriptionInvestigation.investigation_id)
        .filter(PrescriptionInvestigation.investigation_id.in_(ids)).distinct()}
    return used


def _investigation_fields(row):
    from app.models.prescription import INVESTIGATION_KINDS

    name = (request.form.get("name_ar") or "").strip()[:160]
    if not name:
        return False
    row.name_ar = name
    row.name_en = (request.form.get("name_en") or "").strip()[:160] or None
    kind = (request.form.get("kind") or "").strip()
    if kind in INVESTIGATION_KINDS:
        row.kind = kind
    row.category = (request.form.get("category") or "").strip()[:80] or None
    row.unit = (request.form.get("unit") or "").strip()[:20] or None
    return True


@prescriptions_bp.route("/investigations/new", methods=["POST"])
@medical_settings_required
def investigation_new():
    from app.models import Investigation

    row = Investigation(kind="lab", is_active=True)
    if not _investigation_fields(row):
        flash(t("inv_list.need_name"), "error")
        return redirect(url_for("prescriptions.investigations"))
    db.session.add(row)
    db.session.commit()
    flash(t("inv_list.added"), "success")
    return redirect(url_for("prescriptions.investigations"))


@prescriptions_bp.route("/investigations/<int:inv_id>/edit", methods=["POST"])
@medical_settings_required
def investigation_edit(inv_id):
    from app.models import Investigation

    row = db.get_or_404(Investigation, inv_id)
    if not _investigation_fields(row):
        db.session.rollback()
        flash(t("inv_list.need_name"), "error")
        return redirect(url_for("prescriptions.investigations"))
    # Hidden, not gone: a doctor stops finding it, and every order ever
    # written for it keeps its name.
    row.is_active = request.form.get("is_active") == "1"
    db.session.commit()
    flash(t("inv_list.saved"), "success")
    return redirect(request.referrer or url_for("prescriptions.investigations"))


@prescriptions_bp.route("/investigations/<int:inv_id>/delete", methods=["POST"])
@medical_settings_required
def investigation_delete(inv_id):
    """Removed only if nothing was ever ordered under it; otherwise hidden,
    and said so."""
    from app.models import Investigation

    row = db.get_or_404(Investigation, inv_id)
    if row.id in _investigations_in_use([row.id]) or row.analyte_links:
        row.is_active = False
        db.session.commit()
        flash(t("inv_list.hidden_instead"), "warning")
        return redirect(url_for("prescriptions.investigations"))
    db.session.delete(row)
    db.session.commit()
    flash(t("inv_list.deleted"), "success")
    return redirect(url_for("prescriptions.investigations"))


def _patient_hint(patient, lang):
    from app.utils.patients import patient_hint

    return patient_hint(patient, lang)



# ----------------------------------------------- drug shortages, read here --
# GAHAR MMS.03 ev. 6 — what the pharmacy announced as short, read by whoever
# writes prescriptions: so behind the prescriptions module, where the
# writing is. Announcing and ending a shortage stay with the pharmacy.
@prescriptions_bp.route("/shortages")
@module_required("prescriptions")
def shortages():
    from app.utils import dtc
    from app.utils.facility import module_enabled

    return render_template(
        "pharmacy/shortages.html", rows=dtc.active_shortages(),
        may_announce=module_enabled("pharmacy") and (
            current_user.is_admin or current_user.can_access("pharmacy")))
