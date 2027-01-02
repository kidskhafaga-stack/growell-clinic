"""«إدارة موقعك» — the clinic's website from inside the clinic
(``WEBSITE_PLAN.md``, ``utils/site_outside``)."""
from datetime import datetime

from flask import Response, abort, flash, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required

from app.blueprints.website import website_bp
from app.extensions import db
from app.i18n import t
from app.models import SITE_KINDS, ActivityLog, Feedback, Setting, SiteItem
from app.utils import site_outside as site
from app.utils.decorators import admin_required, client_ip

TITLE_MAX = 160
TABS = ("content", "look", "seasons", "hours", "reviews")


def _log(action, entity_id=None, detail=None):
    ActivityLog.record(action, user_id=current_user.id, entity="site",
                       entity_id=entity_id, detail=detail, ip_address=client_ip())


def _back():
    return redirect(url_for("website.index", tab=request.form.get("tab") or None))


@website_bp.route("/", methods=["GET", "POST"])
@login_required
@admin_required
def index():
    if request.method == "POST":
        action = request.form.get("action")
        if action == "texts":
            for name in site.TEXT_KEYS:
                Setting.set(name, (request.form.get(name) or "").strip()[:4000])
            _log("site.texts")
            db.session.commit()
            flash(t("site.saved"), "success")
        elif action == "add":
            kind = request.form.get("kind")
            if kind not in SITE_KINDS:
                abort(400)
            row = SiteItem(kind=kind, created_by=current_user.id,
                           title_ar=(request.form.get("title_ar") or "").strip()[:TITLE_MAX] or None,
                           title_en=(request.form.get("title_en") or "").strip()[:TITLE_MAX] or None,
                           body_ar=(request.form.get("body_ar") or "").strip() or None,
                           body_en=(request.form.get("body_en") or "").strip() or None,
                           sort=request.form.get("sort", type=int) or 0)
            if not (row.title_ar or row.title_en):
                flash(t("site.err_title"), "danger")
                return _back()
            if kind == "video":
                row.url = (request.form.get("url") or "").strip()[:500]
                if not site.video_ok(row.url):
                    flash(t("site.err_video"), "danger")
                    return _back()
            if kind == "article" and request.files.get("image") and request.files["image"].filename:
                # An article's picture (the owner, 27 Dec 2026: «المقالات بصورة»):
                # the same rule as a photo — no child without the family's
                # written consent.
                row.consent_ok = request.form.get("consent_ok") == "1"
                if not row.consent_ok:
                    flash(t("site.err_article_consent"), "danger")
                    return _back()
                try:
                    row.image = site.save_photo(request.files.get("image"))
                except site.SiteError as exc:
                    flash(t(f"site.err_{exc.reason}"), "danger")
                    return _back()
            if kind == "photo":
                row.consent_ok = request.form.get("consent_ok") == "1"
                if not row.consent_ok:
                    flash(t("site.err_consent"), "danger")
                    return _back()
                try:
                    row.image = site.save_photo(request.files.get("image"))
                except site.SiteError as exc:
                    flash(t(f"site.err_{exc.reason}"), "danger")
                    return _back()
            db.session.add(row)
            db.session.flush()
            _log("site.item_add", row.id, kind)
            db.session.commit()
            flash(t("site.saved"), "success")
        elif action in ("show", "hide", "delete"):
            row = db.session.get(SiteItem, request.form.get("item_id", type=int) or 0) or abort(404)
            if action == "delete":
                db.session.delete(row)
            else:
                row.shown = action == "show"
            _log(f"site.item_{action}", row.id, row.kind)
            db.session.commit()
            flash(t("site.saved"), "success")
        elif action in ("review_show", "review_hide"):
            fb = db.session.get(Feedback, request.form.get("feedback_id", type=int) or 0) or abort(404)
            if not fb.publish_ok:
                abort(400)                       # the family did not agree
            fb.site_shown = action == "review_show"
            _log(f"site.{action}", fb.id)
            db.session.commit()
            flash(t("site.saved"), "success")
        elif action == "look":
            site.save_look(request.form)
            _log("site.look", detail=",".join(f"{k}={v}" for k, v in site.look().items()))
            db.session.commit()
            flash(t("site.saved"), "success")
        elif action == "seasons":
            rows = site.save_seasons(request.form)
            _log("site.seasons", detail=str(len(rows)))
            db.session.commit()
            flash(t("site.saved"), "success")
            _seasons_to_parents_page()
        elif action == "hours":
            site.save_hours(request.form)
            _log("site.hours")
            db.session.commit()
            flash(t("site.saved"), "success")
        elif action == "free":
            site.save_free(request.form)
            _log("site.free", detail="on" if site.free_on() else "off")
            db.session.commit()
            flash(t("site.saved"), "success")
        elif action == "pull":
            try:
                n = site.pull_bookings(current_user, client_ip())
                flash(t("site.pulled", n=n), "success")
            except site.SiteError as exc:
                flash(t(f"site.err_{exc.reason}"), "danger")
        else:
            abort(400)
        return _back()

    # «هات مواعيد الطبيب من البرنامج»: the table filled from the doctors'
    # schedules, shown for the clinic to check and save — nothing saved yet.
    hours, hours_filled = site.hours_table(), None
    if request.args.get("fill") == "program":
        from_program = site.hours_from_program()
        hours_filled = "ok" if from_program else "none"
        if from_program:
            hours = from_program
    items = SiteItem.query.order_by(SiteItem.kind, SiteItem.sort, SiteItem.id).all()
    by_kind = {k: [i for i in items if i.kind == k] for k in SITE_KINDS}
    reviews = site.consented_reviews()
    return render_template(
        "website/index.html", kinds=SITE_KINDS, by_kind=by_kind,
        reviews=reviews, review_out=site.review_out,
        texts={k: Setting.get(k) or "" for k in site.TEXT_KEYS},
        configured=site.configured(), published_at=Setting.get(site.PUBLISHED_KEY),
        look=site.look(), looks=site.LOOKS,
        clinic_colour=(Setting.get("clinic_accent") or "").strip(),
        seasons=[(x, site.season_state(x)) for x in site.seasons()],
        season_kinds=site.SEASON_KINDS, season_presets=site.SEASON_PRESETS, max_seasons=site.MAX_SEASONS,
        hours=hours, hours_filled=hours_filled, days=site.DAYS,
        free_on=site.free_on(), free_days=site.free_days(), free_days_max=site.FREE_DAYS_MAX,
        free_preview=_free_preview(), queue_mode=_queue_mode(),
        now_utc=datetime.utcnow(), new_days=site.NEW_DAYS,
        tab=request.args.get("tab") if request.args.get("tab") in TABS else "content")


def _queue_mode():
    from app.utils import queue_turns

    return queue_turns.mode()


def _free_preview():
    """What the site offers now, for the screen — with each day's weekday."""
    from datetime import date as _date

    if not site.free_on():
        return None
    names = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
    got = site.availability()
    for x in got["days"]:
        x["wd"] = names[_date.fromisoformat(x["d"]).weekday()]
    return got


@website_bp.route("/live")
@login_required
@admin_required
def live():
    """The live preview beside the screen (م-١٦): the boxes as site.js draws
    them, with the look being chosen (``?theme=…&colour=…``) before it is
    saved, and ``?season=<n>`` to see a greeting before its dates."""
    lang = "en" if request.args.get("lang") == "en" else "ar"
    # Only the named choices and a #rrggbb colour reach the page: each value
    # is taken from the allowed list, never copied from the address.
    overrides = {}
    for k, allowed in site.LOOKS.items():
        wanted = request.args.get(k) or ""
        overrides[k] = next((a for a in allowed if a == wanted), "")
    if "colour" in request.args:
        wanted = request.args.get("colour") or ""
        # Read as a number and written back, so only #rrggbb can come out.
        overrides["colour"] = (f"#{int(wanted[1:7], 16):06x}"
                               if site._COLOUR.match(wanted) else "")
    season = request.args.get("season", type=int)
    try:
        html = site.live_page(lang, overrides, season_index=season)
    except OSError:
        abort(404)
    return Response(html, mimetype="text/html",
                    headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex"})


@website_bp.route("/preview", methods=["GET", "POST"])
@login_required
@admin_required
def preview():
    """What «انشر على الموقع» will send, the way the site shows it — and the
    button itself lives here, so nothing goes out unseen."""
    if request.method == "POST":
        try:
            site.publish(current_user, client_ip())
            flash(t("site.published"), "success")
        except site.SiteError as exc:
            flash(t(f"site.err_{exc.reason}"), "danger")
        return redirect(url_for("website.preview"))
    lang = "en" if request.args.get("lang") == "en" else "ar"
    return render_template("website/preview.html", s=site.bundle(), L=lang,
                           configured=site.configured(),
                           published_at=Setting.get(site.PUBLISHED_KEY))


@website_bp.route("/photo/<int:item_id>")
@login_required
@admin_required
def photo(item_id):
    row = db.session.get(SiteItem, item_id) or abort(404)
    path = site.photo_path(row.image) or abort(404)
    return send_file(path, max_age=0)


def _seasons_to_parents_page():
    """The parents' page shows the same seasons: send them there too, when it
    is set up. It not answering never stops the website's own save."""
    from app.utils import parents_outside as po

    if not po.configured():
        return
    try:
        po.push_brand()
    except Exception:  # noqa: BLE001 — the page outside is optional here
        flash(t("site.seasons_parents_later"), "info")
