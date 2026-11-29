"""長清單分頁（2026-11-30 走查 W01～W03）：全年級學生、達成率名單、操作紀錄每頁 30 筆。僅為測試資料。"""
import re
from datetime import date, datetime, timedelta, timezone

from app.extensions import db
from app.models import AuditLog, StudentProfile, User
from app.services import paging
from app.services.journey_service import academic_year_of
from tests.test_chief_all_students import app, login  # noqa: F401  （沿用既有的假資料與登入）


def _add_students(app_, count):
    """再加 count 位專一學生（學號 P001 起），名單總數超過一頁。"""
    year = academic_year_of(date.today())
    with app_.app_context():
        for index in range(1, count + 1):
            user = User(username=f"p{index:03d}", display_name=f"測{index:03d}", role="student")
            user.set_password("pw")
            db.session.add(user)
            db.session.flush()
            db.session.add(StudentProfile(user_id=user.id, student_no=f"P{index:03d}", class_name="丙班", admission_year=year))
        db.session.commit()


def _rows(page):
    return re.findall(r"<tr data-list-row>", page.split("<tbody>")[1])


def test_paginate_list_and_bounds():
    data = list(range(65))
    first = paging.paginate(data, None)
    assert first["items"] == list(range(30)) and first["pages"] == 3 and first["total"] == 65 and first["start"] == 1
    last = paging.paginate(data, "3")
    assert last["items"] == list(range(60, 65)) and last["start"] == 61
    assert paging.paginate(data, "99")["page"] == 3       # 超過最後一頁停在最後一頁
    assert paging.paginate(data, "abc")["page"] == 1      # 亂填回第 1 頁
    assert paging.paginate([], 1) == {"items": [], "page": 1, "pages": 1, "total": 0, "start": 0}


def test_chief_students_thirty_per_page_and_keeps_filters(app):  # noqa: F811
    app_, _ = app
    _add_students(app_, 40)
    client = login(app_, "chief")
    page1 = client.get("/staff/students").get_data(as_text=True)
    assert len(_rows(page1)) == 30
    assert "共 43 位，第 1–30 位" in page1 and "第 1 / 2 頁" in page1
    page2 = client.get("/staff/students?page=2").get_data(as_text=True)
    assert len(_rows(page2)) == 13 and "第 31–43 位" in page2
    # 篩選條件跟著分頁走
    by_class = client.get("/staff/students?class_name=丙班").get_data(as_text=True)
    assert "第 1 / 2 頁" in by_class and re.search(r'href="[^"]*page=2[^"]*class_name=|href="[^"]*class_name=[^"]*page=2', by_class)
    # 匯出不受分頁影響：仍是全年級／依班級兩個選項
    assert "data-export-all" in page1 and "data-export-by-class" in page1


def test_chief_students_needs_attention_first(app):  # noqa: F811
    app_, _ = app
    client = login(app_, "chief")
    page = client.get("/staff/students").get_data(as_text=True)
    order = {"有缺口": 0, "資料待確認": 1, "修課中": 2, "已達門檻": 3}
    labels = re.findall(r'list-table__status"><span class="tag [^"]+">([^<]+)</span>', page)
    assert labels and [order[label] for label in labels] == sorted(order[label] for label in labels)


def test_chief_students_filter_panel_closed_until_filtered(app):  # noqa: F811
    app_, _ = app
    client = login(app_, "chief")
    plain = client.get("/staff/students").get_data(as_text=True)
    assert 'id="student-filter-panel" data-list-filter hidden' in plain and 'aria-expanded="false"' in plain
    filtered = client.get("/staff/students?status=check").get_data(as_text=True)
    assert 'id="student-filter-panel" data-list-filter>' in filtered and "篩選（1）" in filtered


def test_audit_logs_default_last_seven_days_and_paged(app):  # noqa: F811
    from app import create_app
    app_ = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "WTF_CSRF_ENABLED": False})
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    with app_.app_context():
        db.create_all()
        admin = User(username="adm", display_name="adm", role="admin")
        admin.set_password("pw")
        db.session.add(admin)
        db.session.flush()
        for index in range(35):
            db.session.add(AuditLog(user_id=None, action="system.backup", created_at=now - timedelta(hours=index)))
        db.session.add(AuditLog(user_id=None, action="system.old", created_at=now - timedelta(days=20)))
        db.session.commit()
    client = app_.test_client()
    client.post("/admin/login", data={"username": "adm", "password": "pw"})
    page = client.get("/admin/audit-logs").get_data(as_text=True)
    body = page.split("<tbody>")[1]
    assert body.count("<tr>") == 30 and "system.old" not in body
    assert "最近 7 天・共 36 筆" in page       # 35 筆備份＋管理員自己登入 1 筆
    assert "第 1 / 2 頁" in page
    second = client.get("/admin/audit-logs?page=2").get_data(as_text=True)
    assert second.split("<tbody>")[1].count("<tr>") == 6
    everything = client.get("/admin/audit-logs?days=0").get_data(as_text=True)
    assert "全部・共 37 筆" in everything and 'id="audit-filter-panel" data-list-filter>' in everything
