"""12-28 大測試第 6 組（B6）修正後的回歸測試：F-16、F-17、X-11、T-06。全部是合成資料，僅為測試資料。"""
import runpy
from pathlib import Path

import pytest

from app import create_app
from app.extensions import db
from tests.test_autobiography import app, program  # noqa: F401
from tests.test_autobiography_suggestions import _context, _quote, setup  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def demo():
    """照 run_demo.py 重建資料庫的順序灌一次示範資料（記憶體資料庫，不開站）。"""
    names = runpy.run_path(str(ROOT / "scripts" / "run_demo.py"), run_name="bigtest_b6_1228")
    demo_app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite://", "TESTING": True})
    with demo_app.app_context():
        db.create_all()
        names["seed"]()
        from app.services import admission_year, roster_seed
        roster_seed.seed()
        names["_seed_roster_records"]()
        names["mark_deferred_demo"]()
        admission_year.switch(115, None)
        db.session.commit()
        added = names["_seed_senior_results"]()
        yield demo_app, names, added
        db.session.remove()


def test_f16_some_seniors_have_met_graduation_and_confirmed_review(demo):
    """F-16：示範資料要有幾位專五「畢業門檻已達成」，備審完成率也要算得出來（原本整欄 0%、—）。"""
    from app.services import meeting_stats
    _app, names, added = demo
    assert added == names["SENIOR_RESULT_COUNT"] == 12
    facts = meeting_stats._collect_now(True)
    met = [item for item in facts if item["grad"] == "met"]
    assert len(met) == 12 and {item["grade"] for item in met} == {5}
    assert sum(1 for item in facts if item["review_done"]) >= 6
    # 沒被挑到的專五學生不受影響：仍然有「修課中」的人，名單才看得出差別
    assert any(item["grade"] == 5 and item["grad"] == "progress" for item in facts)


def test_f17_admission_stats_are_not_all_zero(demo):
    """F-17：升學統計有回報、錄取、報到與畢業去向；再灌一次不會重複。"""
    from app.models import StudentAdmissionResult
    from app.services import admission_results
    _app, names, _added = demo
    _years, default = admission_results.cohorts()
    stats = admission_results.stats(admission_results.cohort_students(default))
    assert stats["reported"] == 12 and stats["got_in"] == 10 and stats["enrolled"] == 9
    assert stats["national"] >= 1 and stats["private"] >= 1
    assert stats["schools"] and stats["channels"] and dict(stats["outcomes"]).get("升學") == 9
    assert all("僅為測試資料" in row["outcome"].note for row in stats["rows"] if row["outcome"])
    assert names["_seed_senior_results"]() == 0 and StudentAdmissionResult.query.count() == 12


def test_x11_other_ports_use_their_own_uploads_and_feedback_file(tmp_path):
    """X-11：臨時測試站各用各的上傳目錄與回報檔；5000、公開展示站與沿用既有資料的站照舊。"""
    paths = runpy.run_path(str(ROOT / "scripts" / "run_demo.py"), run_name="bigtest_b6_paths")["demo_storage_paths"]
    assert paths(tmp_path, 5306) == (tmp_path / "demo-uploads-5306", tmp_path / "feedback_reports-5306.jsonl")
    shared = (tmp_path / "demo-uploads", tmp_path / "feedback_reports.jsonl")
    assert paths(tmp_path, 5000) == shared and paths(tmp_path, 5097) == shared
    assert paths(tmp_path, 5306, existing_instance=str(tmp_path)) == shared


def test_t06_same_or_overlapping_suggestion_is_not_saved_twice(app, setup):  # noqa: F811
    """T-06：同範圍同內容不重複收；範圍重疊時提醒已有待回覆的建議；不重疊的照常收。"""
    from app.models import AutobiographySuggestion
    with app.test_request_context():
        student, _teacher, output = _context(app)
        sid, oid = student.id, output.id
        _text, quote = _quote(output)
    tea = app.test_client()
    tea.post("/staff/login", data={"username": "tea", "password": "pw"})
    url = f"/teacher/students/{sid}/autobiography/{oid}/suggestions"
    first = {"paragraph": 0, "start": 0, "end": 3, "replacement": "老師改的"}
    assert tea.post(url, data=first).status_code == 302
    again = tea.post(url, data=first, follow_redirects=True)
    assert "這則建議已經送出過" in again.get_data(as_text=True)
    overlap = tea.post(url, data={"paragraph": 0, "start": 1, "end": 6, "replacement": "另一種改法"}, follow_redirects=True)
    assert "這段文字已有一則待回覆的建議" in overlap.get_data(as_text=True)
    with app.test_request_context():
        assert AutobiographySuggestion.query.count() == 1
    assert tea.post(url, data={"paragraph": 0, "start": 3, "end": len(quote), "replacement": "後半句"}).status_code == 302
    with app.test_request_context():
        assert AutobiographySuggestion.query.count() == 2
