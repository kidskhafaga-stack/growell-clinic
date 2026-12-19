from flask import Blueprint

# «إدارة موقعك» (WEBSITE_PLAN.md): what the clinic puts on growellclinic.com,
# the preview, «انشر على الموقع», and the site's booking requests.
website_bp = Blueprint("website", __name__, url_prefix="/website")

from app.blueprints.website import routes  # noqa: E402,F401
