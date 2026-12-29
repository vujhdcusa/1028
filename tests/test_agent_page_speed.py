"""升學 Agent 頁與組織圖頁的速度（12-24）：候選校系變多時，查詢次數不能跟著變多。

以下學校、表件皆僅為測試資料。
"""
import pytest
from sqlalchemy import event

from app.extensions import db
from app.models import AdmissionProgram, AdmissionRequiredForm
from app.services import admission_channel_agents as channels
from app.services.transfer_exam import TRANSFER_CATEGORY
from tests.test_agent_org import app, login  # noqa: F401（app 是 fixture）

YEAR = 115
# 五個招生管道各一種；最後一種沒寫招生類別，算在技優
KINDS = [("合成科技大學", "日間部申請入學"), ("合成科技大學", "進修部單獨招生"), ("合成科技大學", TRANSFER_CATEGORY),
         ("合成大學", TRANSFER_CATEGORY), ("合成科技大學", "技優甄審"), ("合成科技大學", None)]


def add_programs(start, count):
    """每種各 count 個候選校系，各帶一份待核准、一份已核准的表件。"""
    for number in range(start, start + count):
        for kind, (school, category) in enumerate(KINDS):
            program = AdmissionProgram(program_code=f"T{number}-{kind}", admission_year=YEAR, school_name=school,
                                       department_name=f"合成系{number}", admission_category=category,
                                       status="candidate", data_origin="agent")
            db.session.add(program)
            for status in ("pending", "confirmed"):
                program.required_form_rows.append(AdmissionRequiredForm(label="合成表件", status=status))
    db.session.commit()


def count_queries(app, client, path):  # noqa: F811
    seen = []
    with app.app_context():
        engine = db.engine

    def note(_conn, _cursor, statement, *_rest):
        seen.append(statement)

    event.listen(engine, "before_cursor_execute", note)
    try:
        response = client.get(path)
    finally:
        event.remove(engine, "before_cursor_execute", note)
    assert response.status_code == 200
    return len(seen)


@pytest.mark.parametrize("path", [f"/admin/agent?channel_year={YEAR}", "/admin/agent/org"])
def test_query_count_does_not_grow_with_programs(app, path):  # noqa: F811
    from app.services import admission_year
    with app.app_context():
        add_programs(0, 1)
        admission_year.switch(YEAR, None)   # 組織圖頁看的是目前使用的學年度
        db.session.commit()
    client = app.test_client()
    login(client, "adm")
    client.get(path)    # 第一次開頁會多做一些只做一次的事，不算
    few = count_queries(app, client, path)
    with app.app_context():
        add_programs(1, 20)
        assert channels.waiting_forms(YEAR)["day"] == 21
    assert count_queries(app, client, path) == few


def test_waiting_counts_match_the_rows_to_approve(app):  # noqa: F811
    """畫面上的待核准數，要和按下「核准」時真的會動到的筆數一樣。"""
    with app.app_context():
        add_programs(0, 3)
        # 這幾種不能算進去：別的學年度、已公開、人工建立的校系
        for number, change in enumerate(({"admission_year": YEAR - 1}, {"status": "published"}, {"data_origin": "manual"})):
            values = {"admission_year": YEAR, "status": "candidate", "data_origin": "agent", **change}
            db.session.add(AdmissionProgram(program_code=f"X{number}", school_name="合成科技大學", department_name="合成系",
                                            admission_category="日間部申請入學", **values))
        db.session.commit()
        programs, forms = channels.waiting_programs(YEAR), channels.waiting_forms(YEAR)
        assert programs == {"skill": 6, "day": 3, "night": 3, "tech_transfer": 3, "univ_transfer": 3}
        for key in channels.CHANNELS:
            assert programs[key] == len(channels.candidates(key, YEAR))
            assert forms[key] == len(channels._pending_forms(key, YEAR)) == programs[key]
        assert {card["key"]: card["waiting"] for card in channels.overview(YEAR)} == programs


def test_approving_forms_does_not_query_each_program(app):  # noqa: F811
    with app.app_context():
        add_programs(0, 10)
        db.session.expunge_all()
        seen = []
        event.listen(db.engine, "before_cursor_execute", lambda *args: seen.append(args[2]))
        assert len(channels._pending_forms("day", YEAR)) == 10
        assert len(seen) == 1
