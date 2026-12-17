"""修業科目表的兩條備用路（2026-12-17 使用者）：自己上傳 PDF、手動改科目和學分。PDF 是科網公開檔案，帳號僅為測試資料。"""
import io
import re

import pytest

from app.extensions import db
from app.models import AuditLog, CurriculumVersion
from app.services import curriculum_agent_service as agent
from tests.test_curriculum_agent import FIXTURES, app, run  # noqa: F401（app 是 fixture）


def client_for(app, username="adm"):
    client = app.test_client()
    client.post("/login", data={"username": username, "password": "pw"})
    with client.session_transaction() as state:
        from app.models import User
        state["user_id"] = User.query.filter_by(username=username).one().id
    return client


def upload(client, year, content, filename="科目表.pdf"):
    return client.post("/admin/curriculum/upload", data={"year": str(year), "file": (io.BytesIO(content), filename)},
                       content_type="multipart/form-data", follow_redirects=True).get_data(as_text=True)


def test_uploaded_pdf_waits_for_confirmation(app):
    client, pdf = client_for(app), (FIXTURES / "114.pdf").read_bytes()
    html = upload(client, 114, pdf)
    version = CurriculumVersion.query.one()
    assert version.status == "candidate" and len(version.courses) == 105 and "人工上傳" in version.summary
    assert "已讀完並通過檢查" in html and agent.credit_rule(114) is None
    assert 'href="upload://' not in html
    assert "已經有這一份" in upload(client, 114, pdf) and CurriculumVersion.query.count() == 1
    client.post(f"/admin/curriculum/{version.id}/publish")
    assert agent.credit_rule(114)["total"] == 220 and agent.credit_rule(114)["source_url"] is None
    assert AuditLog.query.filter_by(action="curriculum.upload").count() == 1


@pytest.mark.parametrize("year, content, filename, message", [
    (114, b"", "a.pdf", "空的"),
    (114, b"MZ\x90\x00" + b"0" * 64, "a.pdf", "不符"),
    (114, b"%PDF-1.4 broken", "a.pdf", "打不開"),
    (114, b"%PDF-1.4", "a.exe", "只接受 PDF"),
    (20, b"%PDF-1.4", "a.pdf", "民國學年度"),
])
def test_bad_uploads_are_refused(app, year, content, filename, message):
    assert message in upload(client_for(app), year, content, filename)
    assert CurriculumVersion.query.count() == 0


def test_wrong_year_is_refused(app):
    assert "不一樣" in upload(client_for(app), 115, (FIXTURES / "114.pdf").read_bytes())
    assert CurriculumVersion.query.count() == 0


def form_of(version, year=None, **changes):
    courses = version.courses
    return {"year": year or version.admission_year, "total": version.total_credits, "required": version.required_credits,
            "elective": version.elective_credits, "origin": [c.id for c in courses], "category": [c.category for c in courses],
            "name": [c.name for c in courses], "credits": [c.credits for c in courses], "hours": [c.hours for c in courses],
            "note": [c.note or "" for c in courses], **changes}


def test_manual_edit_makes_new_version_and_keeps_old(app):
    run(years=(114,))
    base, client = CurriculumVersion.query.one(), client_for(app)
    client.post(f"/admin/curriculum/{base.id}/publish")
    page = client.get(f"/admin/curriculum/{base.id}/edit").get_data(as_text=True)
    assert len(re.findall(r"<tr data-course>", page)) == 106
    form = form_of(base)
    elective = next(i for i, c in enumerate(base.courses) if c.category == "專業選修")
    form["name"][elective], form["credits"][elective] = "測試改名選修", 2
    form["remove"] = [base.courses[elective + 1].id]
    for key, value in (("origin", ""), ("category", "專業選修"), ("name", "測試新增選修"), ("credits", 3), ("hours", 3), ("note", "")):
        form[key].append(value)
    assert client.post(f"/admin/curriculum/{base.id}/edit", data=form).status_code == 302
    new = CurriculumVersion.query.order_by(CurriculumVersion.id.desc()).first()
    names = [course.name for course in new.courses]
    assert new.status == "candidate" and len(names) == 105 and "測試改名選修" in names and "測試新增選修" in names
    assert "手動修改" in new.summary and "測試新增選修" in new.summary
    db.session.refresh(base)
    assert base.status == "published" and "測試新增選修" not in [course.name for course in base.courses]
    client.post(f"/admin/curriculum/{new.id}/publish")
    assert agent.published_versions()[114].id == new.id and base.status == "superseded"
    assert AuditLog.query.filter_by(action="curriculum.edit").count() == 1


def test_manual_edit_still_checks_credits(app):
    run(years=(114,))
    base, client = CurriculumVersion.query.one(), client_for(app)
    form = form_of(base)
    form["credits"][0] += 1
    client.post(f"/admin/curriculum/{base.id}/edit", data=form)
    new = CurriculumVersion.query.order_by(CurriculumVersion.id.desc()).first()
    assert new.id != base.id and new.status == "check_failed"
    client.post(f"/admin/curriculum/{new.id}/publish")
    assert agent.credit_rule(114) is None


def test_bad_rows_keep_what_was_typed(app):
    run(years=(114,))
    base, client = CurriculumVersion.query.one(), client_for(app)
    for field, value, message in (("category", "亂填", "要選類別"), ("credits", "三", "要填數字"), ("name", "", "沒有科目名稱")):
        form = form_of(base)
        form["name"][5] = "我剛打的名稱"
        form[field][3] = value
        response = client.post(f"/admin/curriculum/{base.id}/edit", data=form)
        html = response.get_data(as_text=True)
        assert response.status_code == 400 and message in html and "我剛打的名稱" in html
    assert "沒有東西要存" in client.post(f"/admin/curriculum/{base.id}/edit", data=form_of(base)).get_data(as_text=True)
    assert CurriculumVersion.query.count() == 1


def test_copy_to_year_without_pdf(app):
    run(years=(114,))
    base, client = CurriculumVersion.query.one(), client_for(app)
    client.post(f"/admin/curriculum/{base.id}/edit", data=form_of(base, year=116))
    new = CurriculumVersion.query.filter_by(admission_year=116).one()
    assert new.status == "candidate" and len(new.courses) == 105


def test_only_admin(app):
    run(years=(114,))
    base = CurriculumVersion.query.one()
    for username in ("stf", "stu"):
        client = client_for(app, username)
        assert client.get(f"/admin/curriculum/{base.id}/edit").status_code in (302, 403)
        assert client.post(f"/admin/curriculum/{base.id}/edit", data=form_of(base, year=116)).status_code in (302, 403)
        client.post("/admin/curriculum/upload", data={"year": "114"})
    assert CurriculumVersion.query.count() == 1
