"""工作台第一屏「今天有 N 件要你處理」（企劃書 A1，2026-11-30）。（僅為測試資料）

件數一律沿用首頁原本就有的統計，這裡只驗收斂後的那一句、最多三行分項、連結與權限。
"""
import re
from datetime import datetime, timezone

from app.extensions import db
from app.models import AdmissionProgram, PackageReview, StudentTarget, TransferCreditRecord, User
from app.routes.main import _today_summary
from tests.helpers_staff_app import client_for, staff_app
from tests.test_graduation_case_pages import _user, as_user, pages_app


def block(html):
    found = re.search(r"<section[^>]*data-today.*?</section>", html, re.S)
    assert found, "首頁沒有「今天」摘要"
    return found.group()


def home_block(html, name):
    """12-28 首頁定案：科辦首頁的一塊（data-home-block）。"""
    found = re.search(r'<section[^>]*data-home-block="%s".*?</section>' % name, html, re.S)
    assert found, f"首頁沒有 {name} 這一塊"
    return found.group()


def lines(html):
    """[(連結, 文字)]"""
    return [(href, re.sub(r"<[^>]+>|\s+|→", "", body))
            for href, body in re.findall(r'<a href="([^"]+)"[^>]*>(.*?)</a>', block(html), re.S)]


def test_summary_lists_every_kind_without_other_bucket():
    # 12-02 走查第 31 項：不再併成「其他 N 件」，每一種都列一行、直接連到處理的地方
    summary = _today_summary([(2, "2 件甲", "/a"), (0, "0 件乙", "/b"), (3, "3 件丙", "/c"),
                              (4, "4 件丁", "/d"), (5, "5 件戊", "/e")])

    assert summary["total"] == 14  # 0 件不列
    assert [(row["text"], row["href"]) for row in summary["lines"]] == [
        ("2 件甲", "/a"), ("3 件丙", "/c"), ("4 件丁", "/d"), ("5 件戊", "/e")]


def test_summary_lists_all_three_kinds():
    summary = _today_summary([(1, "甲", "/a"), (1, "乙", "/b"), (1, "丙", "/c")])

    assert [row["text"] for row in summary["lines"]] == ["甲", "乙", "丙"]


def test_teacher_sees_pending_review_and_students_needing_care(tmp_path):
    app = pages_app(tmp_path)
    with app.app_context():
        program = AdmissionProgram(program_code="TA-01", admission_year=116, school_name="測試大學",
                                   department_name="資訊管理系", admission_category="測試入學", status="published")
        db.session.add(program)
        db.session.flush()
        student = User.query.filter_by(username="stu").one()
        db.session.add(StudentTarget(student_id=student.id, rule_version_id=program.id, preference_rank=1))
        db.session.add(PackageReview(student_id=student.id, rule_version_id=program.id, status="pending",
                                     requested_at=datetime.now(timezone.utc)))
        db.session.commit()

    html = as_user(app, "tea").get("/teacher/dashboard").get_data(as_text=True)

    # 12-02 第二輪（第 31 項）：需要關心的學生不算待辦件數，但仍列一行
    assert "今天有 1 件要你處理" in block(html)
    rows = lines(html)
    assert [text for _href, text in rows] == ["1份備審等你確認", "另外有1位學生需要關心（不算待辦）"]
    assert rows[0][0].startswith("/teacher/")  # 直接到那位學生或已篩好的名單
    assert rows[1][0] == "#attention" and 'id="attention"' in html
    assert html.index("data-today") < html.index("data-review-counts")  # 放在最上面


def test_teacher_without_students_has_nothing_today(tmp_path):
    app = pages_app(tmp_path)
    with app.app_context():
        _user("idle", "teacher", "沒帶班導師")
        db.session.commit()

    html = as_user(app, "idle").get("/teacher/dashboard").get_data(as_text=True)

    assert "今天沒有要處理的事" in block(html)
    assert lines(html) == []


def _transfer_pending(app):
    with app.app_context():
        student = User.query.filter_by(username="other").one()
        db.session.add(TransferCreditRecord(student_id=student.id, status="submitted"))  # 學生已申請才算待確認
        db.session.commit()


def test_chief_lines_link_to_filtered_lists(tmp_path):
    app = staff_app(tmp_path)
    _transfer_pending(app)

    html = client_for(app, "staff").get("/staff/dashboard").get_data(as_text=True)
    rows = lines(html)

    # 12-27 電子獎狀整個拿掉：主任的待辦不再有「電子獎狀待核准」
    assert rows[0] == ("/staff/transfer-students?status=pending", "1件轉學抵免待確認")
    # 12-02 走查第 31 項：「要留意的學生」不算待辦，不加進總數
    assert len(rows) == 1
    total = int(re.search(r"今天有 (\d+) 件要你處理", block(html)).group(1))
    assert total == 1
    main = html.split("<main", 1)[1]
    assert main.count("轉學抵免待確認") == 1  # 同一件事工作台只出現一次


def test_assistant_gets_only_own_todos(tmp_path):
    app = staff_app(tmp_path)
    _transfer_pending(app)

    html = client_for(app, "assistant").get("/staff/dashboard").get_data(as_text=True)

    # 12-28 首頁定案第二版：科助的待辦件數改放第一塊「轉學轉科有新案件嗎？」，不再另外列「今天有幾件」那一行
    first = home_block(html, "transfer")
    assert "data-today" not in html
    assert re.search(r'href="/staff/transfer-students\?status=pending"[^>]*data-home-count="credit".*?<strong>1 件</strong>', first, re.S)
    assert "自傳" not in first and "備審" not in first
    assert html.split("<main", 1)[1].count("轉學抵免待確認") == 1  # 同一件事工作台只出現一次


def test_assistant_with_nothing_to_do(tmp_path):
    app = staff_app(tmp_path)

    html = client_for(app, "assistant").get("/staff/dashboard").get_data(as_text=True)

    # 12-28：沒有案件時第一塊寫 0 件與一句白話，不留空白
    first = home_block(html, "transfer")
    assert "<strong>0 件</strong>" in first
    assert "目前沒有等你確認的轉學抵免" in first and "目前沒有等你核對的轉科案件" in first
