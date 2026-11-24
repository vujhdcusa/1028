"""自傳總覽與批量生成必須勾選校系。（僅為測試資料）"""
from app.extensions import db
from app.models import AdmissionProgram, LearningProfileOutput
from tests.test_autobiography import ANSWERS, app, choose_target, login, program  # noqa: F401


def _add_programs(app, category, prefix, count):
    with app.app_context():
        rows = [AdmissionProgram(program_code=f"{prefix}-{i}", admission_year=115, school_name=f"{prefix}大學{i}",
                                 department_name="資訊管理系", admission_category=category, status="published")
                for i in range(count)]
        db.session.add_all(rows)
        db.session.commit()
        return [row.id for row in rows]


def _pick(client, ids, track=None):
    suffix = f"?track={track}" if track else ""
    for pid in ids:
        assert client.post(f"/student/targets{suffix}", data={"program_id": pid}).status_code == 302


def test_overview_without_targets_goes_to_target_list(app):
    response = login(app).get("/student/autobiography/overview")
    assert response.status_code == 302 and "/student/targets" in response.headers["Location"]


def test_overview_lists_every_target_with_write_and_batch_choices(app):
    client = login(app)
    ids = _add_programs(app, "日間部申請入學", "TWO", 2)
    _pick(client, ids)
    page = client.get("/student/autobiography/overview")
    html = page.get_data(as_text=True)
    assert page.status_code == 200
    for pid in ids:
        assert f"/student/autobiography?program_id={pid}" in html
    assert "TWO大學0" in html and "TWO大學1" in html
    assert "/student/autobiography/batch" in html and "data-overview-batch" in html


def test_overview_with_one_target_opens_that_autobiography(app):
    client = login(app)
    choose_target(app, client)
    response = client.get("/student/autobiography/overview")
    assert response.status_code == 302
    assert f"/student/autobiography?program_id={program(app)}" in response.headers["Location"]


def test_bare_autobiography_url_goes_to_overview_when_several_targets(app):
    client = login(app)
    _pick(client, _add_programs(app, "日間部申請入學", "TWO", 2))
    response = client.get("/student/autobiography")
    assert response.status_code == 302 and "/student/autobiography/overview" in response.headers["Location"]
    assert client.get("/student/autobiography?program_id=%d" % _first_target(app)).status_code == 200


def _first_target(app):
    from app.models import StudentTarget
    with app.app_context():
        return StudentTarget.query.order_by(StudentTarget.id).first().rule_version_id


def test_batch_page_shows_unchecked_choices_for_both_tracks(app):
    client = login(app)
    _pick(client, _add_programs(app, "日間部申請入學", "TWO", 2))
    _pick(client, _add_programs(app, "插大（轉學考）", "TRF", 3), track="transfer")
    for track, count in (("twotech", 2), ("transfer", 3)):
        html = client.get(f"/student/autobiography/batch?track={track}").get_data(as_text=True)
        assert html.count('name="program_id"') == count
        assert " checked" not in html.split("data-batch-choice-list")[1].split("</fieldset>")[0]
        assert "預計產生" in html and "data-batch-count" in html


def test_transfer_batch_requires_choice_and_only_generates_chosen(app):
    client = login(app)
    ids = _add_programs(app, "插大（轉學考）", "TRF", 3)
    _pick(client, ids, track="transfer")
    assert client.post("/student/autobiography/batch/start?track=transfer").status_code == 400
    response = client.post("/student/autobiography/batch/start?track=transfer", data={"program_id": ids[1]})
    assert response.status_code == 200
    status = client.get(f"/student/autobiography/batch/{response.get_json()['job_id']}/status").get_json()
    assert [item["program_id"] for item in status["items"]] == [ids[1]]
    assert client.post("/student/autobiography/batch/start?track=transfer",
                       data={"program_id": [ids[0], ids[0]]}).status_code == 400
    assert client.post("/student/autobiography/batch/start?track=transfer", data={"program_id": 999999}).status_code == 400


def test_entries_point_to_overview(app):
    client = login(app)
    _pick(client, _add_programs(app, "日間部申請入學", "TWO", 2))
    html = client.get("/help").get_data(as_text=True)
    assert 'href="/student/autobiography/overview"' in html
