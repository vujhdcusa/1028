"""各班證照張數表（2026-12-28）：一列一班、一欄一種證照，每格「已拿到／目標」。
全部是假資料，僅為測試資料；不連線。"""
from datetime import date
from io import BytesIO

import openpyxl
import pytest

from app import create_app
from app.extensions import db
from app.models import CredentialRecord, StudentProfile, SystemSetting, User
from app.services import credential_class_stats as stats
from app.services.journey_service import academic_year_of

YEAR = academic_year_of(date.today())


@pytest.fixture
def app():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "WTF_CSRF_ENABLED": False})
    with app.app_context():
        db.create_all()
        for name, role, title in (("chief", "staff", "主任"), ("assist", "staff", "科助"), ("clerk", "staff", "其他行政人員"),
                                  ("teach", "teacher", None)):
            user = User(username=name, display_name=f"測試{name}", role=role, job_title=title)
            user.set_password("pw")
            db.session.add(user)
        db.session.commit()
    return app


def add_student(no, class_name, certs=(), active=True, year=YEAR):
    """certs：[(證照名稱, 級別, 確認狀態)]。僅為測試資料。"""
    user = User(username=no, display_name=f"測試學生{no}", role="student", is_active=active)
    user.set_password("pw")
    db.session.add(user)
    db.session.flush()
    db.session.add(StudentProfile(user_id=user.id, student_no=no, class_name=class_name, admission_year=year))
    for name, level, status in certs:
        db.session.add(CredentialRecord(student_id=user.id, credential_name=name, level=level, confirmation_status=status))
    db.session.commit()
    return user


def row(data, class_name):
    return next(item for item in data["rows"] if item["class_name"] == class_name)


def cell(line, key):
    return next(item for item in line["cells"] if item["key"] == key)


def login(app, name):
    client = app.test_client()
    path = "/staff/login" if name in ("chief", "assist", "clerk", "teach") else "/login"
    assert client.post(path, data={"username": name, "password": "pw"}).status_code == 302
    return client


# ---- 目標張數：四捨五入 ----

@pytest.mark.parametrize("students, tenths, expected", [
    (28, 8, 22),   # 22.4
    (27, 8, 22),   # 21.6
    (47, 5, 24),   # 23.5 進位
    (45, 5, 23),   # 22.5 進位（內建 round 會給 22）
    (25, 6, 15),   # 剛好整數
    (0, 8, 0),
    (1, 4, 0),     # 0.4
])
def test_target_rounds_half_up(students, tenths, expected):
    assert stats.target_count(students, tenths) == expected


def test_no_target_column_returns_none():
    assert stats.target_count(30, None) is None


# ---- 名稱比對 ----

@pytest.mark.parametrize("name, level, expected", [
    ("電腦軟體應用丙級", "丙級", "soft_c"),
    ("電腦軟體應用", "丙級", "soft_c"),
    ("電 腦 軟 體 應 用 (丙級)", None, "soft_c"),
    ("電腦軟體應用乙級", "乙級", "soft_b"),
    ("網頁設計丙級", "丙級", "web_c"),
    ("網頁設計乙級", "乙級", "other"),          # 表上只有丙級
    ("電腦硬體裝修", "丙級", "hard_c"),
    ("電腦軟體設計丙級", "丙級", "design_c"),
    ("會計事務-資訊項", "丙級", "acct_info_c"),
    ("會計事務－資訊項", "丙級", "acct_info_c"),   # 全形
    ("會計事務—資訊項", "丙級", "acct_info_c"),   # 破折號
    ("會計事務–資訊項", "丙級", "acct_info_c"),
    ("會計事務─資訊項", "丙級", "acct_info_c"),
    ("會計事務丙級-資訊項", "丙級", "acct_info_c"),
    ("會計事務（人工項）", "丙級", "acct_manual_c"),
    ("會計事務丙級", "丙級", "unsplit"),
    ("會計事務乙級", "乙級", "other"),
    ("資料庫應用乙級", "乙級", "other"),
    ("中文輸入", None, "other"),
])
def test_column_of(name, level, expected):
    assert stats.column_of(CredentialRecord(credential_name=name, level=level)) == expected


def test_uses_graduation_service_normaliser():
    from app.services import graduation_check_service
    assert stats._squash is graduation_check_service._squash  # 沒有另寫一套


# ---- 統計 ----

def test_dash_variants_count_in_same_column(app):
    with app.app_context():
        for index, name in enumerate(("會計事務-資訊項", "會計事務－資訊項", "會計事務—資訊項", "會計事務 ─ 資訊項")):
            add_student(f"D{index}", "五資五甲", [(name, "丙級", "confirmed")])
        data = stats.build()
        assert cell(row(data, "五資五甲"), "acct_info_c")["got"] == 4
        assert data["unsplit"] == 0 and data["other"] == 0


def test_unconfirmed_and_inactive_do_not_count(app):
    with app.app_context():
        add_student("U1", "五資三甲", [("電腦軟體應用丙級", "丙級", "confirmed"), ("網頁設計丙級", "丙級", "pending"),
                                   ("電腦硬體裝修丙級", "丙級", "rejected")])
        add_student("U2", "五資三甲", [("電腦軟體應用丙級", "丙級", "confirmed")], active=False)
        add_student("U3", "五資三甲", [("電腦軟體應用丙級", "丙級", "confirmed")], year=None)
        line = row(stats.build(), "五資三甲")
        assert line["students"] == 1
        assert cell(line, "soft_c")["got"] == 1 and cell(line, "web_c")["got"] == 0 and cell(line, "hard_c")["got"] == 0


def test_same_student_same_certificate_counts_once(app):
    with app.app_context():
        add_student("S1", "五資二甲", [("電腦軟體應用丙級", "丙級", "confirmed"), ("電腦軟體應用", "丙級", "confirmed")])
        assert cell(row(stats.build(), "五資二甲"), "soft_c")["got"] == 1


def test_exact_duplicate_rows_count_once_everywhere(app):
    """每位學生每種證照算一張：七個欄位、未分項、其他證照都一樣。僅為測試資料。"""
    with app.app_context():
        add_student("R1", "五資二乙", [("電腦軟體應用丙級", "丙級", "confirmed"), ("電腦軟體應用丙級", "丙級", "confirmed"),
                                   ("會計事務丙級", "丙級", "confirmed"), ("會計事務丙級", "丙級", "confirmed"),
                                   ("中文輸入", None, "confirmed"), ("中文輸入", None, "confirmed"),
                                   ("資料庫應用乙級", "乙級", "confirmed")])
        add_student("R2", "五資二乙", [("電腦軟體應用丙級", "丙級", "confirmed"), ("中文輸入", None, "confirmed")])
        data = stats.build()
        line = row(data, "五資二乙")
        assert cell(line, "soft_c")["got"] == 2          # 兩位學生各一張，R1 重複的那筆不多算
        assert line["unsplit"] == 1 and data["unsplit"] == 1
        assert data["other"] == 3                        # R1：中文輸入、資料庫應用乙級；R2：中文輸入


def test_unsplit_listed_separately_and_other_only_counted(app):
    with app.app_context():
        add_student("A1", "五資四甲", [("會計事務丙級", "丙級", "confirmed"), ("資料庫應用乙級", "乙級", "confirmed")])
        add_student("A2", "五資四甲", [("會計事務", "丙級", "confirmed"), ("中文輸入", None, "confirmed")])
        data = stats.build()
        line = row(data, "五資四甲")
        assert line["unsplit"] == 2 and data["unsplit"] == 2 and data["other"] == 2
        assert all(item["got"] == 0 for item in line["cells"])     # 未分項、其他都不算進任何一欄


def test_targets_met_flag_and_total(app):
    with app.app_context():
        for index in range(5):   # 5 人：八成＝4、六成＝3、五成＝2.5→3、四成＝2
            add_student(f"M{index}", "五資五甲", [("電腦軟體應用丙級", "丙級", "confirmed")] if index < 4 else [])
        for index in range(3):   # 3 人：八成＝2.4→2
            add_student(f"N{index}", "五資一甲", [("電腦軟體應用丙級", "丙級", "confirmed")] if index < 1 else [])
        data = stats.build()
        assert [item["class_name"] for item in data["rows"]] == ["五資一甲", "五資五甲"]   # 依年級排
        five, one = row(data, "五資五甲"), row(data, "五資一甲")
        assert (cell(five, "soft_c")["got"], cell(five, "soft_c")["target"], cell(five, "soft_c")["met"]) == (4, 4, True)
        assert (cell(one, "soft_c")["got"], cell(one, "soft_c")["target"], cell(one, "soft_c")["met"]) == (1, 2, False)
        assert cell(five, "hard_c")["target"] == 3 and cell(five, "acct_info_c")["target"] == 2
        assert cell(five, "acct_manual_c")["target"] is None and cell(five, "acct_manual_c")["met"] is False
        total = data["total"]
        assert total["students"] == 8 and cell(total, "soft_c")["got"] == 5 and cell(total, "soft_c")["target"] == 6


def test_empty_school_and_class_without_certificates(app):
    with app.app_context():
        data = stats.build()
        assert data["rows"] == [] and data["students"] == 0 and data["other"] == 0
        add_student("E1", "五資一乙")
        add_student("E2", None)
        data = stats.build()
        assert row(data, "五資一乙")["students"] == 1 and row(data, "未分班")["students"] == 1
        assert all(item["got"] == 0 for item in row(data, "五資一乙")["cells"])


# ---- 路由與畫面 ----

def test_permissions(app):
    with app.app_context():
        add_student("P1", "五資五甲", [("電腦軟體應用丙級", "丙級", "confirmed")])
    for path in ("/staff/credential-classes", "/staff/credential-classes/export.xlsx"):
        assert login(app, "chief").get(path).status_code == 200
        assert login(app, "assist").get(path).status_code == 200
        assert login(app, "clerk").get(path).status_code == 403
        assert login(app, "teach").get(path).status_code in (302, 403)
        assert login(app, "P1").get(path).status_code in (302, 403)
        assert app.test_client().get(path).status_code in (302, 401, 403)


def test_assistant_blocked_when_chief_turns_permission_off(app):
    with app.app_context():
        db.session.add(SystemSetting(key="assistant_perm.meeting_view", value="0"))
        db.session.commit()
    assert login(app, "assist").get("/staff/credential-classes").status_code == 403
    assert login(app, "chief").get("/staff/credential-classes").status_code == 200


def test_page_shows_counts_without_student_names(app):
    with app.app_context():
        for index in range(5):
            add_student(f"M{index}", "五資五甲", [("電腦軟體應用丙級", "丙級", "confirmed")] if index < 4 else
                        [("會計事務丙級", "丙級", "confirmed"), ("資料庫應用乙級", "乙級", "confirmed")])
    html = login(app, "chief").get("/staff/credential-classes").get_data(as_text=True)
    table = html.split("data-cert-table")[1].split("</table>")[0]
    assert "五資五甲" in table and "4／4" in table and "達標" in table and "還差 3 張" in table
    assert table.count('scope="col"') == 9 and 'scope="row"' in table
    assert "測試學生" not in table and "導師" not in table
    assert "每位學生算一張）：1 張" in html and "另有其他證照 1 張未列入" in html and "每位學生每種證照算一張" in html
    assert "統計時間" in html and "window.print()" in html and "<details" not in html.split("data-cert-page")[1].split("</section>")[0]


def test_empty_page_has_explanation(app):
    html = login(app, "chief").get("/staff/credential-classes").get_data(as_text=True)
    assert "data-cert-empty" in html and "data-cert-table" not in html


def test_sidebar_entry_for_chief_and_assistant_only(app):
    for name, shown in (("chief", True), ("assist", True), ("clerk", False)):
        html = login(app, name).get("/staff/dashboard").get_data(as_text=True)
        assert ("/staff/credential-classes" in html) is shown, name


def test_excel_matches_screen_and_writes_audit_log(app):
    from app.models import AuditLog
    with app.app_context():
        for index in range(5):
            add_student(f"M{index}", "五資五甲", [("電腦軟體應用丙級", "丙級", "confirmed")] if index < 4 else [])
    response = login(app, "chief").get("/staff/credential-classes/export.xlsx")
    sheet = openpyxl.load_workbook(BytesIO(response.data)).active
    header = [c.value for c in sheet[1]]
    line = [c.value for c in sheet[2]]
    assert header[:4] == ["班級", "學生人數", "軟體應用丙級 已拿到", "軟體應用丙級 目標（8 成）"]
    assert line[:4] == ["五資五甲", 5, 4, 4] and sheet.cell(row=3, column=1).value == "合計"
    assert "測試學生" not in "".join(str(c.value) for r in sheet.iter_rows() for c in r)
    with app.app_context():
        assert AuditLog.query.filter_by(action="staff.credential_classes_export").count() == 1
