from flask import Blueprint

# «إدارة موقعك» (WEBSITE_PLAN.md): what a clinic puts on its own website,
# the preview, «انشر على الموقع», and the site's booking requests.
website_bp = Blueprint("website", __name__, url_prefix="/website")


@website_bp.before_request
def _part_switched_on():
    """Off with its part ('website', ``utils/facility.FACILITY_PARTS``): a
    clinic without a website of its own does not reach it, by link or by
    address. Off until somebody switches it on (``OFF_PARTS``)."""
    from flask import abort
    from flask_login import current_user

    from app.utils.facility import module_enabled

    # Somebody not signed in goes to the sign-in page first, as on every
    # other screen (tests/test_permission_sweep.py) — a 404 before that would
    # make the screens look public.
    if current_user.is_authenticated and not module_enabled("website"):
        abort(404)


from app.blueprints.website import routes  # noqa: E402,F401
