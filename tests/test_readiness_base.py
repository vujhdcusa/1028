"""準備度改成「基本分往上加」（11-29，老師 11-26／11-27 試用：什麼都沒準備卻顯示高分是錯的）。
基本分 20，其餘 80 分照簡章配分比例分給各評分項目；缺件比對頁和推薦排序頁同一個數字，畫面要說明怎麼算。"""
import re

from app.extensions import db
from app.models import Portfolio, StudentTarget, User
from app.services.admission_service import published_programs
from app.services.gap_service import READINESS_BASE, analyze_gap
from tests.test_admission_services import make_program, make_student
from tests.test_autobiography import app, login  # noqa: F401


def test_nothing_prepared_is_only_base_and_points_add_up(app):
    with app.app_context():
        _check_base_points()


def _check_base_points():
    student = make_student("base_only")
    program = make_program([("競賽成果", 60, "competition"), ("自傳", 20, "autobiography"), ("面試說明", 20, "")])
    gap = analyze_gap(student, program)
    assert READINESS_BASE == 20 and gap["base"] == 20
    assert gap["readiness"] == 20  # 什麼都沒準備：只有基本分，不會是高分
    assert [item["max_points"] for item in gap["items"]] == [48, 16, 16]  # 80 × 配分比例
    db.session.add(Portfolio(student_id=student.id, title="僅為測試資料", category="competition", status="confirmed"))
    db.session.flush()
    gap = analyze_gap(student, program)
    assert gap["items"][0]["points"] == 24  # 1 筆＝一半
    assert gap["readiness"] == round(gap["base"] + sum(item["points"] for item in gap["items"])) == 44


def test_gap_and_matching_show_same_number_with_explanation(app):
    client = login(app)
    with app.app_context():
        student = User.query.filter_by(username="stu").one()
        program = next(p for p in published_programs() if p.items)
        expected = analyze_gap(student, program)["readiness"]
        db.session.add(StudentTarget(student_id=student.id, rule_version_id=program.id))
        db.session.commit()
        pid = program.id
    gap_page = client.get(f"/student/targets/{pid}").get_data(as_text=True)
    assert f"準備度 {expected}% 怎麼算？" in gap_page and "基本分 20 分" in gap_page
    assert "不是錄取機率" in gap_page and "簡章配分" in gap_page
    # 11-30：完成比例的判斷規則要寫在畫面上，老師問「依據什麼」時答得出來
    assert "完成比例怎麼判斷" in gap_page and "1 筆算一半、2 筆以上算滿" in gap_page
    matching = client.get("/student/matching?show=500").get_data(as_text=True)
    card = matching.split(f'id="match-{pid}"', 1)[1].split("</li>", 1)[0] if f'id="match-{pid}"' in matching else ""
    if card and "準備度" in card:
        assert f"準備度 <strong>{expected}%</strong>" in card and f"準備度 {expected}% 怎麼算？" in card
    assert "基本分 20 分" in matching


def test_top_menu_splits_targets_and_review(app):
    html = login(app).get("/student/dashboard").get_data(as_text=True)
    nav = html.split('id="student-mainnav"', 1)[1].split("</nav>", 1)[0]
    labels = re.findall(r"<a [^>]*>([^<]+)", nav)
    assert labels[:2] == ["目標校系", "備審資料"] and "目標與備審" not in html
    assert 'href="/student/targets"' in nav and 'href="/student/workbench"' in nav
