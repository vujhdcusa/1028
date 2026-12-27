"""加目標校系後留在原頁，可以連續加好幾個（11-26 老師：加一個就跳頁、要回來才能加下一個，很不人性化）。"""
from app.extensions import db
from app.models import AdmissionProgram, StudentTarget
from app.services.admission_service import published_programs
from tests.test_autobiography import app, login  # noqa: F401


def _two_programs(app):
    with app.app_context():
        return [program.id for program in published_programs()][:2]


def test_add_target_stays_on_list_with_filters_and_opens_row(app):
    client = login(app)
    first, second = _two_programs(app)
    response = client.post("/student/targets?track=twotech&major=home", data={"program_id": first})
    assert response.status_code == 302
    location = response.headers["Location"]
    assert "/student/targets?" in location and f"/student/targets/{first}" not in location
    assert "track=twotech" in location and "major=home" in location
    assert f"added={first}" in location and location.endswith(f"#target-program-{first}")
    page = client.get(location.split("#")[0]).get_data(as_text=True)
    assert "已加入志願序" in page  # 12-02：「目標校系」改叫志願序
    assert f'id="target-program-{first}" open' in page
    # 不用回上一頁，直接在同一頁加第二個
    assert client.post("/student/targets?track=twotech", data={"program_id": second}).status_code == 302
    with app.app_context():
        assert {t.rule_version_id for t in StudentTarget.query.all()} == {first, second}


def test_add_target_from_matching_returns_to_matching(app):
    client = login(app)
    first, _ = _two_programs(app)
    response = client.post("/student/targets", data={"program_id": first, "next": "/student/matching?sort=gain"})
    # 11-29：回到推薦排序頁同一間的卡片（帶 added、錨點），卡片區打開並寫「已加入」
    location = response.headers["Location"]
    assert "/student/matching?sort=gain&added=" in location and location.endswith(f"#match-{first}")
    page = client.get(location.split("#")[0]).get_data(as_text=True)
    assert "已加入志願序" in page  # 12-02：「目標校系」改叫志願序
    if f'id="match-{first}"' in page:
        assert '<details class="match-cards mb-1" open' in page


def test_add_target_ignores_outside_next(app):
    client = login(app)
    first, _ = _two_programs(app)
    response = client.post("/student/targets", data={"program_id": first, "next": "https://evil.example/"})
    assert "evil.example" not in response.headers["Location"]
    assert "/student/targets?" in response.headers["Location"]


def test_adding_existing_target_stays_and_says_so(app):
    client = login(app)
    first, _ = _two_programs(app)
    client.post("/student/targets", data={"program_id": first})
    response = client.post("/student/targets", data={"program_id": first})
    assert f"/student/targets/{first}" not in response.headers["Location"]
    page = client.get(response.headers["Location"].split("#")[0]).get_data(as_text=True)
    # 12-28 大測試 S-13：本來就在志願序裡，那一列改寫「已經在志願序裡」，不再寫「已加入志願序」
    assert "已經在志願序裡" in page and f'id="target-program-{first}" open' in page
    with app.app_context():
        assert StudentTarget.query.filter_by(rule_version_id=first).count() == 1


def test_matching_add_forms_carry_next(app):
    client = login(app)
    page = client.get("/student/matching").get_data(as_text=True)
    if 'name="program_id"' in page:
        assert 'name="next" value="/student/matching' in page
