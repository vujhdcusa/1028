import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app import create_app
from app.extensions import db
from app.models import LearningCourseRecord, StudentProfile, StudentTarget, User
from app.services import guide_service
from app.services.admission_service import import_seed_programs
from app.services.guide_service import MAX_CARDS, SNOOZE_HOURS, guide_cards


@pytest.fixture()
def app():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "WTF_CSRF_ENABLED": False})
    with app.app_context():
        db.create_all()
        import_seed_programs()
        yield app


def make_student(grade_year_offset=0, username="s1"):
    """admission_year 讓學生落在指定年級（以今天算）。"""
    from app.services.journey_service import academic_year_of
    from datetime import date

    admission = academic_year_of(date.today()) - grade_year_offset
    user = User(username=username, display_name=username, role="student")
    user.set_password("pw")
    db.session.add(user)
    db.session.flush()
    db.session.add(StudentProfile(user_id=user.id, student_no=username, class_name="甲", admission_year=admission))
    db.session.commit()
    return user


def ids(cards):
    return [card["id"] for card in cards]


def test_first_year_student_sees_welcome_cards(app):
    with app.test_request_context():
        cards = guide_cards(make_student(0))

    # 11-26 指導老師：先有目標才知道要準備什麼，還沒選目標時第一張是選目標
    assert ids(cards)[:2] == ["pick-target", "welcome"]
    assert len(cards) <= MAX_CARDS


def test_never_more_than_three_cards(app):
    with app.test_request_context():
        for offset in range(5):
            assert len(guide_cards(make_student(offset, username=f"s{offset}"))) <= MAX_CARDS


def test_cards_are_short_and_have_one_button(app):
    with app.test_request_context():
        for offset in range(5):
            for card in guide_cards(make_student(offset, username=f"s{offset}")):
                assert len(card["text"]) <= 40, card
                assert card["button"] and card["href"]


def test_card_disappears_when_done(app):
    with app.test_request_context():
        user = make_student(0)
        assert "first-save" in ids(guide_cards(user))
        db.session.add(LearningCourseRecord(student_id=user.id, school_year=1, course_name="程式",
                                            normalized_course_name="程式", score=90))
        db.session.commit()
        assert "first-save" not in ids(guide_cards(user))


def test_target_card_disappears_after_choosing_target(app):
    from app.models import AdmissionProgram

    with app.test_request_context():
        user = make_student(0)
        assert "pick-target" in ids(guide_cards(user))
        db.session.add(StudentTarget(student_id=user.id, rule_version_id=AdmissionProgram.query.first().id))
        db.session.commit()
        assert "pick-target" not in ids(guide_cards(user))


def test_snoozed_card_hidden_until_time_passes(app):
    with app.test_request_context():
        user = make_student(0)
        now = datetime.now(timezone.utc)
        snoozed = {"welcome": (now - timedelta(hours=1)).isoformat()}
        assert "welcome" not in ids(guide_cards(user, snoozed=snoozed, now=now))
        later = now + timedelta(hours=SNOOZE_HOURS + 1)
        assert "welcome" in ids(guide_cards(user, snoozed=snoozed, now=later))


def test_fifth_year_student_gets_apply_cards(app):
    with app.test_request_context():
        cards = guide_cards(make_student(4))

    assert "target-five" in ids(cards) or "grad-next" in ids(cards)


def test_dashboard_shows_cards_and_snooze_hides_one(app):
    client = app.test_client()
    with app.app_context():
        make_student(0, username="stu")
    client.post("/login", data={"username": "stu", "password": "pw"})

    # 12-01 使用者：首頁一次只放一張卡
    page = client.get("/student/dashboard").get_data(as_text=True)
    shown = re.findall(r'data-guide-card="([^"]+)"', page)
    assert len(shown) == 1
    first = shown[0]

    response = client.post("/student/guide/snooze", data={"card": first})
    assert response.status_code in (200, 204, 302)
    page = client.get("/student/dashboard").get_data(as_text=True)
    assert f'data-guide-card="{first}"' not in page and "data-guide-card=" in page   # 收掉後換下一張


def test_snooze_rejects_unknown_card(app):
    client = app.test_client()
    with app.app_context():
        make_student(0, username="stu")
    client.post("/login", data={"username": "stu", "password": "pw"})

    assert client.post("/student/guide/snooze", data={"card": "../x"}).status_code == 400


def test_snooze_requires_student(app):
    assert app.test_client().post("/student/guide/snooze", data={"card": "welcome"}).status_code == 401


def test_fifth_year_cards_do_not_repeat_the_same_destination(app):
    """11-04 實測：專五有待確認文件、沒有目標時，「確認上傳」「選校系」各出現兩張。"""
    from app.models import SourceDocument
    with app.test_request_context():
        user = make_student(4, username="s5")
        db.session.add(SourceDocument(owner_id=user.id, document_type="transcript", display_name="t.pdf",
                                      file_path="x", sha256="0" * 64, status="extracted"))
        db.session.commit()
        cards = guide_cards(user)

    hrefs = [card["href"].split("?")[0] for card in cards]
    assert len(hrefs) == len(set(hrefs))


def test_fourth_year_internship_card_links_to_internship_form(app):
    with app.test_request_context():
        cards = guide_cards(make_student(3))
    card = next(c for c in cards if c["id"] == "internship")
    assert "category=internship" in card["href"]


def test_every_card_on_home_can_be_snoozed(app):
    """11-29 實測：「選目標校系」卡按稍後再說，整頁跳「資料沒有存」。"""
    client = app.test_client()
    with app.app_context():
        make_student(0, username="stu")
    client.post("/login", data={"username": "stu", "password": "pw"})
    # 12-01 使用者：首頁一次只放一張卡；一張一張按「稍後再說」，每張都能收、下一張接著出現，「選目標校系」也會輪到
    seen = []
    for _ in range(10):
        shown = re.findall(r'data-guide-card="([^"]+)"', client.get("/student/dashboard").get_data(as_text=True))
        if not shown:
            break
        assert len(shown) == 1, shown
        seen.append(shown[0])
        assert client.post("/student/guide/snooze", data={"card": shown[0]}).status_code == 302, shown[0]
    assert "pick-target" in seen
    assert 'data-guide-card="pick-target"' not in client.get("/student/dashboard").get_data(as_text=True)


def test_every_card_id_in_the_service_is_allowed_to_snooze():
    """以後新增卡片忘了放進白名單，這裡要先失敗。"""
    source = Path(guide_service.__file__).read_text(encoding="utf-8")
    used = set(re.findall(r'_card\("([a-z-]+)"', source))
    assert used and used <= set(guide_service.CARD_IDS), used - set(guide_service.CARD_IDS)
