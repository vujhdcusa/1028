"""12-02 夜：同一件事在兩個地方算法不一樣（邏輯不一致）與伺服器端防呆。測試資料都是假的，僅為測試資料。"""
from app.extensions import db
from app.models import StudentTarget, User
from tests.test_autobiography import app, login  # noqa: F401
from tests.test_favorites_and_preferences import _programs


def _prefer_in_reverse(app, client, count=3):
    """依序加入 A、B、C 進志願序，再把 C 移到第 1 志願（加入時間順序 ≠ 志願順序）。"""
    ids = _programs(app, count, prefix="LC")
    for pid in ids:
        assert client.post("/student/targets", data={"program_id": pid}).status_code == 302
    last = ids[-1]
    for _ in range(count - 1):
        assert client.post("/student/targets/preferences",
                           data={"move": "up", "move_id": last}).status_code == 302
    with app.app_context():
        stu = User.query.filter_by(username="stu").one()
        ranks = {row.rule_version_id: row.preference_rank
                 for row in StudentTarget.query.filter_by(student_id=stu.id)}
    assert ranks[last] == 1
    return ids


def test_home_target_list_follows_preference_order(app):
    """首頁「目標校系」要照志願序排（和志願序頁、導師端一致），不是照加入時間。"""
    client = login(app)
    ids = _prefer_in_reverse(app, client)
    page = client.get("/student/dashboard").get_data(as_text=True)
    first, last = f"/student/targets/{ids[0]}\"", f"/student/targets/{ids[-1]}\""
    block = page[page.index("target-mini"):]
    assert block.index(last) < block.index(first)


def test_progress_main_target_is_first_preference(app):
    """主線進度「缺件比對」連到第 1 志願，不是最早加入的那一所。"""
    from app.services.student_progress import student_progress
    client = login(app)
    ids = _prefer_in_reverse(app, client)
    with app.test_request_context():
        stu = User.query.filter_by(username="stu").one()
        assert student_progress(stu)["program"].id == ids[-1]


def test_default_import_year_uses_taiwan_date(monkeypatch):
    """下一屆招生學年度要用臺灣日期判斷：臺灣 8/1 凌晨（UTC 還是 7/31）就該換成下一學年度，和導師範圍等其他地方一致。"""
    from datetime import datetime as real_datetime, timezone
    from app.routes import admin

    moment = real_datetime(2026, 7, 31, 17, 0, tzinfo=timezone.utc)  # 臺灣時間 2026-08-01 01:00

    class FakeDatetime(real_datetime):
        @classmethod
        def now(cls, tz=None):
            return moment.astimezone(tz) if tz else moment.replace(tzinfo=None)

    monkeypatch.setattr(admin, "datetime", FakeDatetime)
    assert admin._default_import_year() == 116


def test_teacher_pending_count_matches_roster_after_move_to_favorite(app):
    """導師工作台「N 份備審等你確認」和學生名單的「等你確認」要一致：學生把校系移回收藏後，
    那份送審只保留成歷史，名單不再列，工作台件數也不能再算（導師統計只算志願序）。"""
    from app.models import PackageReview
    from app.services import teacher_attention
    from app.services.teacher_export import build_class_overview_rows
    client = login(app)
    ids = _programs(app, 2, prefix="RC")
    for pid in ids:
        client.post("/student/targets", data={"program_id": pid})
    with app.app_context():
        stu = User.query.filter_by(username="stu").one()
        for pid in ids:
            db.session.add(PackageReview(student_id=stu.id, rule_version_id=pid, status="pending"))
        db.session.commit()
    assert client.post(f"/student/targets/{ids[0]}/to-favorite").status_code == 302
    with app.app_context():
        stu = User.query.filter_by(username="stu").one()
        roster_pending = build_class_overview_rows([stu])[0]["pending"]
        assert roster_pending == 1
        assert teacher_attention.review_counts([stu])["pending"] == roster_pending


def test_certificate_name_dash_and_width_variants_still_count():
    """畢業門檻證照比對：OCR 或學生打字常見的破折號（– — ─ ‐）、全形英數與空白，
    和「會計事務-資訊項」「會計事務－資訊項」應該算同一張（原本只認半形 - 和全形 －）。"""
    from app.models import CredentialRecord
    from app.services import graduation_check_service as svc
    for name in ("會計事務–資訊項", "會計事務—資訊項", "會計事務─資訊項", "會計事務‐資訊項", "會計事務 - 資訊項"):
        assert svc.classify_credential(CredentialRecord(credential_name=name, level="丙級")) == "丙級", name
    assert svc.classify_credential(CredentialRecord(credential_name="電腦軟體應用", level="丙級")) == "丙級"


def test_double_submit_new_record_creates_only_one(app):
    """新增經歷連按兩次（前端鎖按鈕失效、網路慢重送）：同樣內容在很短時間內再送一次，只留一筆。
    隔一段時間或內容不同就照常新增（同名活動不同學期是合理的）。"""
    from app.models import Portfolio
    client = login(app)
    form = {"title": "連按測試志工", "category": "service", "school_year": "2", "semester": "1",
            "description": "僅為測試資料"}
    first = client.post("/student/portfolio", data=form)
    second = client.post("/student/portfolio", data=form)
    assert first.status_code == second.status_code == 302
    client.post("/student/portfolio", data={**form, "semester": "2"})
    with app.app_context():
        rows = Portfolio.query.filter_by(title="連按測試志工").all()
        assert sorted(row.semester for row in rows) == [1, 2]
