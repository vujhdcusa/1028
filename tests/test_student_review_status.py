"""學生送審狀態：目標清單頁首的各狀態件數、被退回的原因與「去修改」、已送審的新版說明。僅為測試資料。"""
import re

from app.extensions import db
from app.models import AdmissionProgram, PackageReview, StudentTarget, User
from app.services import student_review_status
from tests.test_autobiography import app, login  # noqa: F401


def _setup(app):
    """四個目標：沒送、等待中、已確認、被退回（原因為假資料）。回傳 (學生, 四個校系編號)。"""
    with app.app_context():
        stu = User.query.filter_by(username="stu").one()
        ids = []
        for index in range(4):
            program = AdmissionProgram(program_code=f"RS-{index}", admission_year=115, school_name=f"測試學校{index}",
                                       department_name="資訊管理系", admission_category="日間部申請入學",
                                       status="published")
            db.session.add(program)
            db.session.flush()
            db.session.add(StudentTarget(student_id=stu.id, rule_version_id=program.id, preference_rank=index + 1))
            ids.append(program.id)
        for pid, status, comment in ((ids[1], "pending", None), (ids[2], "confirmed", None),
                                     (ids[3], "needs_revision", "專題成果請補上你負責的部分（測試用）")):
            db.session.add(PackageReview(student_id=stu.id, rule_version_id=pid, status=status, comment=comment))
        db.session.commit()
        return stu.id, ids


def test_summary_counts_each_status_once(app):
    with app.app_context():
        student_id, ids = _setup(app)
        programs = [db.session.get(AdmissionProgram, pid) for pid in ids]
        summary = student_review_status.summarize(db.session.get(User, student_id), programs)
        assert summary["counts"] == {"unsent": 1, "pending": 1, "confirmed": 1, "needs_revision": 1}
        assert summary["rows"][ids[3]]["comment"].startswith("專題成果")
        assert summary["rows"][ids[0]]["status"] == "unsent"


def test_summary_uses_only_latest_review_per_program(app):
    with app.app_context():
        student_id, ids = _setup(app)
        # 被退回後學生重送：最新一筆是等待中，退回那筆不能再算
        db.session.add(PackageReview(student_id=student_id, rule_version_id=ids[3], status="pending"))
        db.session.commit()
        programs = [db.session.get(AdmissionProgram, pid) for pid in ids]
        counts = student_review_status.summarize(db.session.get(User, student_id), programs)["counts"]
        assert counts == {"unsent": 1, "pending": 2, "confirmed": 1, "needs_revision": 0}


def test_target_page_header_shows_counts_and_return_reason(app):
    client = login(app)
    _, ids = _setup(app)
    html = client.get("/student/targets").get_data(as_text=True)
    assert 'data-review-counts' in html
    counts = re.sub(r"<[^>]+>", "", html.split("data-review-counts", 1)[1].split("</ul>", 1)[0])
    counts = re.sub(r"\s+", " ", counts)
    for label in ("尚未送出 1", "等待導師 1", "導師已確認 1", "需要修改 1"):
        assert label in counts
    assert "專題成果請補上你負責的部分（測試用）" in html
    assert f'/student/targets/{ids[3]}#review' in html and "去修改" in html


def test_submitted_rows_say_later_edits_become_new_version(app):
    client = login(app)
    _setup(app)
    html = client.get("/student/targets").get_data(as_text=True)
    assert html.count("之後修改會另存新版") == 2  # 等待中、已確認各一筆；沒送、被退回的不顯示


def test_no_reviews_means_no_return_block(app):
    client = login(app)
    html = client.get("/student/targets").get_data(as_text=True)
    assert "去修改" not in html
    assert "之後修改會另存新版" not in html


def test_gap_page_tells_submitted_version_note(app):
    client = login(app)
    _, ids = _setup(app)
    assert "之後修改會另存新版" in client.get(f"/student/targets/{ids[2]}").get_data(as_text=True)
    assert "之後修改會另存新版" not in client.get(f"/student/targets/{ids[0]}").get_data(as_text=True)


def test_rows_and_buttons_carry_filter_keys(app):
    client = login(app)
    _setup(app)
    html = client.get("/student/targets").get_data(as_text=True)
    for key in ("unsent", "pending", "confirmed", "needs_revision"):
        assert f'data-review-key="{key}"' in html and f'data-filter="{key}"' in html


# ---- P-04：被退回要出現在「我的五年」首頁（待處理件數、今天先完成哪一步、下一步） ----

def test_returned_programs_helper_lists_only_latest_returned(app):
    with app.app_context():
        student_id, ids = _setup(app)
        stu = db.session.get(User, student_id)
        assert [p.id for p in student_review_status.returned_programs(stu)] == [ids[3]]
        db.session.add(PackageReview(student_id=student_id, rule_version_id=ids[3], status="pending"))
        db.session.commit()
        assert student_review_status.returned_programs(stu) == []  # 重送後最新一筆不是退回


def test_home_pending_counts_returned_programs(app):
    from app.services.journey_home import journey_home
    from app.services.journey_service import build_journey
    with app.app_context(), app.test_request_context():
        student_id, ids = _setup(app)
        stu = db.session.get(User, student_id)
        assert journey_home(stu, build_journey(stu))["summary"]["pending"] == 1


def test_home_page_shows_returned_card_with_reason_link(app):
    client = login(app)
    _, ids = _setup(app)
    html = client.get("/student/dashboard").get_data(as_text=True)
    assert "導師請你修改" in html
    assert re.search(rf'href="[^"]*/{ids[3]}[^"]*#review"', html)  # 卡片直接連到該校系的送審區
    assert re.search(r"待處理\s*<b>1</b>", html)


def test_guide_card_returned_comes_first_and_points_to_gap_page(app):
    from app.services.guide_service import guide_cards
    with app.app_context(), app.test_request_context():
        student_id, ids = _setup(app)
        cards = guide_cards(db.session.get(User, student_id))
        assert cards[0]["id"] == "returned-review"
        assert "測試學校3" in cards[0]["text"]
        assert cards[0]["href"].endswith(f"{ids[3]}") or f"/{ids[3]}" in cards[0]["href"]
        # 走查 P0-1：首頁卡片直接帶出退回留言前 30 字
        assert "專題成果請補上你負責的部分" in cards[0]["text"]


def test_progress_next_action_prefers_returned_review(app):
    from app.services.student_progress import student_progress
    with app.app_context(), app.test_request_context():
        student_id, ids = _setup(app)
        action = student_progress(db.session.get(User, student_id))["next"]
        assert "退回" in action["text"] or "修改" in action["text"]
        assert "測試學校3" in action["text"]
