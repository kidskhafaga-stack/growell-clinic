"""What the clinic puts on its website (``WEBSITE_PLAN.md``).

One row per service, article, video link or photo. Nothing here comes from a
child's file: a photo with a child goes out only once somebody ticked that
the parents agreed in writing (``consent_ok``).
"""
from datetime import datetime

from app.extensions import db

#: The kinds, in the order the screen and the site list them.
SITE_KINDS = ("service", "article", "video", "photo")


class SiteItem(db.Model):
    __tablename__ = "site_items"

    id = db.Column(db.Integer, primary_key=True)
    kind = db.Column(db.String(10), nullable=False, index=True)
    title_ar = db.Column(db.String(160))
    title_en = db.Column(db.String(160))
    body_ar = db.Column(db.Text)
    body_en = db.Column(db.Text)
    # A video's https link (YouTube / TikTok / Facebook only).
    url = db.Column(db.String(500))
    # A photo's file, under ``upload_dir("site")``.
    image = db.Column(db.String(120))
    # «الأهل وافقوا كتابة على نشر الصورة» — a photo is never shown without it.
    consent_ok = db.Column(db.Boolean, default=False, nullable=False)
    shown = db.Column(db.Boolean, default=True, nullable=False)
    sort = db.Column(db.Integer, default=0, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    created_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow,
                           onupdate=datetime.utcnow)

    def title(self, lang="ar"):
        return (self.title_en if lang == "en" else self.title_ar) or self.title_ar or self.title_en or ""

    def body(self, lang="ar"):
        return (self.body_en if lang == "en" else self.body_ar) or self.body_ar or self.body_en or ""
