"""導師、科主任看得到學生線上填的學校指定表件；只能看，不是自己班的和科助都看不到。"""
import re

import pytest

from app.extensions import db
from app.models import AuditLog, ClassAdvisor, StudentSchoolForm, StudentTarget, User
from app.services import audit_service, package_zip
from app.services.teacher_scope import effective_school_year
from tests.test_school_form_online import ANSWERS, DOCX, app, blank, ids, lines_of, login, url  # noqa: F401（app 是 fixture）


@pytest.fixture()
def site(app):  # noqa: F811
    with app.app_context():
        for username, role, title in (("t_a", "teacher", None), ("t_b", "teacher", None), ("chief", "staff", "主任"), ("helper", "staff", "科助")):
            user = User(username=username, display_name=username, role=role)
            if title:
                user.job_title = title
            user.set_password("pw")
            db.session.add(user)
            db.session.flush()
            if username == "t_a":
                db.session.add(ClassAdvisor(teacher_id=user.id, class_name="資管科五甲", school_year=effective_school_year()))
        db.session.commit()
    login(app).post(url(app), data={**ANSWERS, "traits": ""})
    return app


def target(site, role="teacher", student="111534903", number=1):
    with site.app_context():
        return f"/{role}/students/{User.query.filter_by(username=student).one().id}/targets/{ids(site)[0]}/school-forms/{number}"


def page(site, who, role, student="111534903"):
    with site.app_context():
        student_id = User.query.filter_by(username=student).one().id
    response = login(site, who).get(f"/{role}/students/{student_id}")
    assert response.status_code == 200
    return response.get_data(as_text=True)


@pytest.mark.parametrize("who,role", [("t_a", "teacher"), ("chief", "staff")])
def test_sees_what_the_student_filled_and_what_is_missing(site, who, role):
    html = page(site, who, role)
    rows = re.findall(r"<li data-school-form=.*?</li>", html, re.S)
    assert "還沒填完：個人特質" in rows[0] and target(site, role) in rows[0]
    assert all("學生還沒有填" in row for row in rows[1:])
    response = login(site, who).get(target(site, role))
    assert response.status_code == 200 and response.mimetype == DOCX
    assert "1.專題/作業/作品集名稱：失物招領網站" in lines_of(response.data)
    from urllib.parse import unquote
    name = unquote(response.headers["Content-Disposition"])
    assert "合成903" in name and "你的資料" not in name
    with site.app_context():
        log = AuditLog.query.filter_by(action="staff.school_form_download").one()
        assert log.user_id == User.query.filter_by(username=who).one().id
        assert audit_service.label(log.action) == "下載學生填的學校指定表件"


def test_other_teacher_assistant_and_students_are_blocked(site):
    assert login(site, "t_b").get(target(site)).status_code == 403
    assert login(site, "helper").get(target(site, "staff")).status_code == 403
    assert "data-school-forms" not in page(site, "helper", "staff")
    for role in ("teacher", "staff"):
        assert login(site, "111534904").get(target(site, role)).status_code in (302, 403)
    assert site.test_client().get(target(site)).status_code in (302, 401, 403)
    with site.app_context():
        assert AuditLog.query.filter_by(action="staff.school_form_download").count() == 0


def test_unsaved_form_is_never_shown_as_the_students_words(site):
    assert "學生還沒有填" in page(site, "t_a", "teacher", "111534904")
    for path in (target(site, student="111534904"), target(site, number=99)):
        assert login(site, "t_a").get(path).status_code == 404


def test_favorite_only_program_is_hidden(site):
    with site.app_context():
        student = User.query.filter_by(username="111534903").one()
        StudentTarget.query.filter_by(student_id=student.id, rule_version_id=ids(site)[0]).one().is_favorite = True
        db.session.commit()
    assert login(site, "t_a").get(target(site)).status_code == 404
    assert login(site, "chief").get(target(site, "staff")).status_code == 404


def test_school_site_down_goes_back_with_a_reason(site, monkeypatch):
    monkeypatch.setattr(package_zip, "_school_form", lambda item, fetch, year=None: (None, "暫時下載不到"))
    response = login(site, "t_a").get(target(site), follow_redirects=True)
    assert response.status_code == 200 and "現在產生不出這張表" in response.get_data(as_text=True)


def test_viewing_changes_nothing(site):
    with site.app_context():
        before = [(row.answers_json, row.updated_at) for row in StudentSchoolForm.query]
    page(site, "t_a", "teacher")
    login(site, "t_a").get(target(site))
    assert login(site, "t_a").post(target(site)).status_code == 405
    with site.app_context():
        assert [(row.answers_json, row.updated_at) for row in StudentSchoolForm.query] == before
