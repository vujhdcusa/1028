"""12-02 走查清單第 5 項：課程規則學年度範圍、中文錯誤、不重複產生草稿（僅為測試資料）。"""
from app.models import LearningProfileOutput
from tests.test_learning_profile_e2e import login, p0_app


def _count(app):
    with app.app_context():
        return LearningProfileOutput.query.count()


def test_school_year_out_of_range_shows_chinese_and_stays(tmp_path):
    app = p0_app(tmp_path)
    client = app.test_client()
    login(client, "student_demo")
    for bad in ("1", "-1", "abc", "", "999"):
        response = client.post("/student/learning-profile/generate", data={"school_year": bad}, follow_redirects=True)
        page = response.get_data(as_text=True)
        assert response.status_code == 200
        assert "school_year is required" not in page
        assert "課程規則學年度請填 100～" in page
        assert "outputs-disclosure" in page
    assert _count(app) == 0


def test_same_sources_do_not_duplicate_drafts(tmp_path):
    app = p0_app(tmp_path)
    client = app.test_client()
    login(client, "student_demo")
    first = client.post("/student/learning-profile/generate", data={"school_year": "115"}, follow_redirects=True)
    assert "已產生 115 學年度的 4 份成果草稿" in first.get_data(as_text=True)
    assert _count(app) == 4
    second = client.post("/student/learning-profile/generate", data={"school_year": "115"}, follow_redirects=True)
    assert "沒有重複產生" in second.get_data(as_text=True)
    assert _count(app) == 4
