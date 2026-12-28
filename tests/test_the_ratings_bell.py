"""«وصل تقييم جديد»: the families' ratings in the bell, and at the bottom of
any open page. Counted from the last time this person opened «إجابات
الاستبيان»; red when one of them is low (the complaints' own line)."""
import json
import uuid
from datetime import datetime, timedelta


def _rating(db, stars=5, nps=None, ago=timedelta(minutes=1)):
    from app.models import Feedback

    db.session.add(Feedback(token=uuid.uuid4().hex, status="submitted",
                            service_rating=stars, doctor_rating=stars, nps=nps,
                            submitted_at=datetime.utcnow() - ago))
    db.session.commit()


def _bell(clinic, who):
    from app.models import User
    from app.utils.notifications import get_notifications, invalidate

    invalidate()

    with clinic["app"].app_context():
        user = User.query.filter_by(username=who).first()
        return {i["key"]: i for i in get_notifications(user)}


def test_a_new_rating_is_in_the_bell_until_the_answers_are_opened(clinic):
    with clinic["app"].app_context():
        _rating(clinic["db"], stars=5)
    item = _bell(clinic, "boss")["new_ratings"]
    assert item["count"] == 1 and item["severity"] == "info"
    assert item["endpoint"] == "messages.satisfaction_answers"
    assert clinic["sign_in"]("boss").get("/messages/satisfaction/answers").status_code == 200
    assert "new_ratings" not in _bell(clinic, "boss")


def test_a_low_one_turns_it_red(clinic):
    with clinic["app"].app_context():
        _rating(clinic["db"], stars=5)
        _rating(clinic["db"], stars=1)
    item = _bell(clinic, "boss")["new_ratings_low"]
    assert item["count"] == 2 and item["severity"] == "danger"


def test_only_this_week_counts(clinic):
    with clinic["app"].app_context():
        from app.models import User
        from app.utils import rating_bell
        boss = User.query.filter_by(username="boss").first()
        rating_bell.mark_seen(boss, now=datetime.utcnow() - timedelta(days=40))
        _rating(clinic["db"], ago=timedelta(days=20))
        _rating(clinic["db"], ago=timedelta(days=2))
    assert _bell(clinic, "boss")["new_ratings"]["count"] == 1


def test_someone_without_the_inbox_is_not_told(clinic):
    with clinic["app"].app_context():
        _rating(clinic["db"])
    keys = _bell(clinic, "doc")
    assert "new_ratings" not in keys and "new_ratings_low" not in keys


def test_the_beat_carries_the_ratings_and_the_page_shows_the_notice(clinic):
    with clinic["app"].app_context():
        _rating(clinic["db"])
    from app.utils.notifications import invalidate
    invalidate()
    boss = clinic["sign_in"]("boss")
    assert boss.get("/beat").get_json()["ratings"] == 1
    html = boss.get("/dashboard", follow_redirects=True).get_data(as_text=True)
    assert "data-new-rating" in html and "/messages/satisfaction/answers" in html
    assert json.dumps("وصل تقييم جديد") in html


def test_the_guide_tells_of_it():
    from app.utils import handbook

    assert "وصل تقييم جديد" in repr(handbook.__dict__)
