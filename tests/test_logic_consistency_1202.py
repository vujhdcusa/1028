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
