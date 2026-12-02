"""12-02 使用者：「只能輸入英文和數字的欄位都要做防呆，行事曆除外」。
登入帳號欄用注音選字還是打得進中文。前端：全站共用 data-ascii＋app/static/js/ascii-fields.js；
後端：app/services/ascii_fields.py 在每個登記過的路由再檢查一次。僅為測試資料（合成假資料）。"""
import json
import re
from pathlib import Path

import pytest

from app import create_app
from app.extensions import db
from app.models import StudentProfile, User
from app.services import ascii_fields

ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = ROOT / "app" / "templates"

# 盤點結果：畫面檔 → 只能打英數字的欄位（行事曆 student_schedule.html 刻意不列）
ASCII_INPUTS = {
    "partials/login_parts.html": {"username": "account"},
    "forgot_password.html": {"username": "account", "code": "digits"},
    "account_password.html": {"backup_email": "email"},
    "admin_accounts.html": {"student_no": "student-no", "school_email": "email", "username": "account",
                            "school_account": "email-local"},
    "transfer_reviews.html": {"student_no": "student-no", "school_email": "email"},
    "two_factor_account.html": {"code": "digits"},
    "two_factor_setup.html": {"code": "digits"},
    "two_factor_verify.html": {"code": "code"},
    "admin_rules.html": {"code": "code"},
    "admin_agent.html": {"url": "url"},
    "admin_maintenance.html": {"url": "url"},
    "admin_programs.html": {"source_url": "url"},
    "admin_schools.html": {"website_url": "url", "admission_url": "url", "url": "url"},
    "staff_form_detail.html": {"source_url": "url"},
    "staff_forms.html": {"source_url": "url"},
    "student_portfolio_form.html": {"external_url": "url"},
    "partials/transfer_plan_form.html": {"brochure_url": "url"},
    "student_internship_resume.html": {"email": "email"},
    "certificate_verify.html": {"code": "code"},
}


def make_app():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True,
                      "CSRF_ENABLED": False, "TWO_FACTOR_REQUIRED": False})
    with app.app_context():
        db.create_all()
        admin = User(username="adm01", display_name="合成管理員", role="admin")
        student = User(username="111534998", display_name="合成學生", role="student")
        for user in (admin, student):
            user.set_password("Garden2026walk")
            db.session.add(user)
        db.session.flush()
        db.session.add(StudentProfile(user_id=student.id, student_no="111534998", class_name="資五甲",
                                      admission_year=111))
        db.session.commit()
    return app


def client_as(app, username):
    client = app.test_client()
    with app.app_context():
        user_id = User.query.filter_by(username=username).one().id
    with client.session_transaction() as session:
        session["user_id"] = user_id
    return client


@pytest.mark.parametrize("kind,good,bad", [
    ("account", ["111534105", "teacher.lin", "a_b-c@x"], ["我我燦燦", "abc 123", "１１１５３４１０５"]),
    ("student-no", ["113534105"], ["１１３５３４１０５", "11353410五", "a1"]),
    ("email", ["name@gmail.com", "a.b+c@stu.ukn.edu.tw"], ["我@gmail.com", "name@gmail", "ｎａｍｅ@gmail.com"]),
    ("email-local", ["113534105"], ["學生", "a@b"]),
    ("digits", ["123456"], ["１２３４５６", "12三456"]),
    ("code", ["ABCD-1234", "software"], ["軟體", "ＡＢＣ"]),
    ("url", ["https://www.ukn.edu.tw/a?b=1", "https://zh.wikipedia.org/wiki/%E8%B3%87"],
     ["https://www.ukn.edu.tw/招生", "https://a b.tw", "ｈｔｔｐｓ://a.tw"]),
])
def test_rules_accept_ascii_and_refuse_chinese_or_fullwidth(kind, good, bad):
    assert all(ascii_fields.is_valid(kind, value) for value in good)
    for value in bad:
        assert not ascii_fields.is_valid(kind, value), value
        assert "不能有中文" in ascii_fields.problem(kind, value, "欄位")


def test_every_guarded_route_exists():
    app = make_app()
    endpoints = {rule.endpoint for rule in app.url_map.iter_rules()}
    assert not [name for name in ascii_fields.GUARDED if name not in endpoints]


def test_templates_mark_every_ascii_field_with_shared_attributes():
    """前端：每一格都有 data-ascii、inputmode、autocapitalize="off"、spellcheck="false"。"""
    for template, fields in ASCII_INPUTS.items():
        html = (TEMPLATES / template).read_text(encoding="utf-8")
        for name, kind in fields.items():
            tags = [tag for tag in re.findall(r"<input\b[^>]*>", html)
                    if f'name="{name}"' in tag and 'type="hidden"' not in tag and not re.search(r"\shidden[\s>]", tag)]
            assert tags, (template, name)
            for tag in tags:
                assert f'data-ascii="{kind}"' in tag, (template, name, tag)
                assert 'inputmode="' in tag and 'autocapitalize="off"' in tag and 'spellcheck="false"' in tag


def test_calendar_fields_are_left_alone():
    html = (TEMPLATES / "student_schedule.html").read_text(encoding="utf-8")
    assert "data-ascii" not in html


def test_shared_script_is_on_every_page_and_handles_ime():
    app = make_app()
    html = app.test_client().get("/login").get_data(as_text=True)
    assert "js/ascii-fields.js" in html
    assert 'data-ascii="account"' in html and 'inputmode="email"' in html and 'inputmode="latin"' not in html
    script = (ROOT / "app" / "static" / "js" / "ascii-fields.js").read_text(encoding="utf-8")
    # 選字中不打斷、選完字／離開欄位／送出前都再清一次（以前只在 compositionend 清，失焦時中文會留下）
    for hook in ('"compositionend"', "isComposing", '"blur"', '"change"', '"submit"', "preventDefault"):
        assert hook in script, hook


def test_server_refuses_chinese_student_no_and_keeps_other_fields():
    app = make_app()
    client = client_as(app, "adm01")
    referer = "http://localhost/admin/accounts"
    res = client.post("/admin/accounts/student", headers={"Referer": referer},
                      data={"student_no": "１１３五３４１０５", "display_name": "合成新生", "class_name": "資一甲",
                            "admission_year": "113", "school_email": ""})
    assert res.status_code == 302 and res.headers["Location"] == referer
    with client.session_transaction() as session:
        refill = session["ascii_refill"]
        flashes = session["_flashes"]
    assert refill["action"] == "/admin/accounts/student" and refill["bad"] == ["student_no"]
    assert refill["values"]["display_name"] == ["合成新生"] and "student_no" not in refill["values"]
    assert any("學號只能打半形數字" in message for _, message in flashes)
    with app.app_context():
        assert User.query.filter_by(display_name="合成新生").first() is None
    page = client.get("/admin/accounts").get_data(as_text=True)
    assert "學號只能打半形數字" in page
    data = json.loads(re.search(r'<script type="application/json" id="ascii-refill">(.*?)</script>', page).group(1))
    assert data["values"]["display_name"] == ["合成新生"]
    assert "ascii-refill" not in client.get("/admin/accounts").get_data(as_text=True)  # 只帶回一次


def test_server_refuses_without_referrer_with_chinese_message():
    res = make_app().test_client().post("/forgot-password/code", data={"code": "１２３４５６"})
    assert res.status_code == 400 and "驗證碼只能打半形數字" in res.get_data(as_text=True)


def test_two_factor_code_with_chinese_is_refused():
    res = make_app().test_client().post("/login/two-factor", data={"code": "一二三四五六"})
    assert res.status_code == 400 and "驗證碼只能打英文字母和數字" in res.get_data(as_text=True)


def test_student_link_with_chinese_is_refused_and_nothing_saved():
    from app.models import TransferPlan
    app = make_app()
    client = client_as(app, "111534998")
    res = client.post("/student/transfer-plans", headers={"Referer": "http://localhost/student/transfer-plans"},
                      data={"school_name": "合成大學", "department_name": "資管系", "brochure_url": "https://合成.tw/簡章"})
    assert res.status_code == 302
    with app.app_context():
        assert TransferPlan.query.count() == 0


def test_valid_ascii_values_pass_the_guard():
    app = make_app()
    client = client_as(app, "adm01")
    res = client.post("/admin/accounts/student", headers={"Referer": "http://localhost/admin/accounts"},
                      data={"student_no": "113534111", "display_name": "合成新生", "class_name": "資五甲",
                            "admission_year": "113", "school_email": "113534111@stu.ukn.edu.tw"})
    with client.session_transaction() as session:
        assert "ascii_refill" not in session
    assert res.status_code == 302


def test_fullwidth_student_no_and_chinese_school_email_refused_in_service():
    from app.services import transfer_student_service as service
    assert not service.STUDENT_NO.fullmatch("１１３５３４１０５")
    app = make_app()
    with app.app_context():
        admin = User.query.filter_by(username="adm01").one()
        with pytest.raises(ValueError, match="只能打英文字母"):
            service.create(admin, {"student_no": "113534222", "display_name": "合成轉學生", "class_name": "資五甲",
                                   "admission_year": "113", "school_email": "學生@stu.ukn.edu.tw",
                                   "password": "Garden2026walk"})


def test_certificate_verify_explains_chinese_code():
    html = make_app().test_client().get("/verify?code=軟體").get_data(as_text=True)
    assert "驗證碼只能打英文字母和數字" in html
