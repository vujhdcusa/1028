"""收藏與志願序（12-02 使用者定案）。測試資料都是假的，僅為測試資料。

- 收藏：不設上限，只代表喜歡。
- 志願序：二技最多 5 所、可排序；只有志願序能產生備審與自傳、送導師（後端擋）。
- 從志願序移回收藏：已產生的備審保留成歷史，看得到但不能再送審。
- 導師統計只算志願序，收藏另計。
- 兩頁上方都有切換按鈕，目前那頁標 aria-current="page"。
"""
from app.extensions import db
from app.models import AdmissionProgram, PackageReview, StudentTarget, User
from tests.test_autobiography import app, login  # noqa: F401


def _programs(app, count, prefix="FAV"):
    """建立 count 個二技校系（僅為測試資料）。"""
    with app.app_context():
        rows = [AdmissionProgram(program_code=f"{prefix}-{index:02d}", admission_year=115,
                                 school_name=f"測試學校{index}", department_name="資訊管理系",
                                 admission_category="日間部申請入學", status="published")
                for index in range(count)]
        db.session.add_all(rows)
        db.session.commit()
        return [row.id for row in rows]


def _rows(app):
    with app.app_context():
        stu = User.query.filter_by(username="stu").one()
        return {row.rule_version_id: (row.is_favorite, row.preference_rank)
                for row in StudentTarget.query.filter_by(student_id=stu.id)}


def test_favorites_have_no_limit(app):
    client = login(app)
    ids = _programs(app, 12)
    for pid in ids:
        assert client.post("/student/targets", data={"program_id": pid, "list": "favorite"}).status_code == 302
    rows = _rows(app)
    assert len(rows) == 12 and all(fav and rank is None for fav, rank in rows.values())
    page = client.get("/student/favorites").get_data(as_text=True)
    assert "♥ 收藏 12" in page and page.count("data-favorite-id=") == 12


def test_sixth_preference_is_blocked_with_explanation(app):
    client = login(app)
    ids = _programs(app, 6)
    for pid in ids[:5]:
        assert client.post("/student/targets", data={"program_id": pid}).status_code == 302
    response = client.post("/student/targets", data={"program_id": ids[5]})
    assert response.status_code == 409
    assert "志願序最多 5 所，請先移除一所，或先留在收藏" in response.get_data(as_text=True)
    # 收藏一樣可以加，不受 5 所限制
    assert client.post("/student/targets", data={"program_id": ids[5], "list": "favorite"}).status_code == 302
    # 從收藏頁按「加入志願序」：滿了回收藏頁並說明
    response = client.post("/student/targets", data={"program_id": ids[5], "from": "favorites"})
    assert response.status_code == 302 and response.headers["Location"].endswith("/student/favorites")
    page = client.get("/student/favorites").get_data(as_text=True)
    assert "志願序最多 5 所" in page and "data-prefs-full" in page
    assert _rows(app)[ids[5]] == (True, None)


def test_favorite_promotes_into_preferences_and_ranks(app):
    client = login(app)
    ids = _programs(app, 3)
    for pid in ids:
        client.post("/student/targets", data={"program_id": pid, "list": "favorite"})
    for pid in ids[::-1]:
        assert client.post("/student/targets", data={"program_id": pid, "from": "favorites",
                                                     "next": "/student/favorites"}).status_code == 302
    rows = _rows(app)
    assert [rows[pid] for pid in ids[::-1]] == [(False, 1), (False, 2), (False, 3)]
    # 往上移：第 3 志願換到第 2
    assert client.post("/student/targets/preferences", data={"move": "up", "move_id": ids[0],
                                                             "next": "/student/preferences"}).status_code == 302
    rows = _rows(app)
    assert rows[ids[0]] == (False, 2) and rows[ids[1]] == (False, 3)


def test_lower_grades_can_rank_preferences(app):
    """12-02 使用者：每個年級都能排志願序（原本專三不能排是錯的）。"""
    from datetime import date

    from app.models import StudentProfile
    from app.services.journey_service import academic_year_of
    with app.app_context():
        stu = User.query.filter_by(username="stu").one()
        StudentProfile.query.filter_by(user_id=stu.id).one().admission_year = academic_year_of(date.today()) - 2  # 專三
        db.session.commit()
    client = login(app)
    ids = _programs(app, 2)
    for pid in ids:
        client.post("/student/targets", data={"program_id": pid})
    assert client.post("/student/targets/preferences", data={"move": "down", "move_id": ids[0]}).status_code == 302
    rows = _rows(app)
    assert rows[ids[0]] == (False, 2) and rows[ids[1]] == (False, 1)


def test_move_back_to_favorites_keeps_history_but_blocks_review_and_package(app):
    client = login(app)
    ids = _programs(app, 3)
    for pid in ids:
        client.post("/student/targets", data={"program_id": pid})
    with app.app_context():
        stu = User.query.filter_by(username="stu").one()
        db.session.add(PackageReview(student_id=stu.id, rule_version_id=ids[0], status="confirmed"))
        db.session.commit()
    assert client.post(f"/student/targets/{ids[0]}/to-favorite").status_code == 302
    rows = _rows(app)
    assert rows[ids[0]] == (True, None) and rows[ids[1]] == (False, 1) and rows[ids[2]] == (False, 2)
    # 歷史保留：送審紀錄還在、缺件頁看得到並說明原因
    with app.app_context():
        assert PackageReview.query.filter_by(rule_version_id=ids[0]).count() == 1
    gap = client.get(f"/student/targets/{ids[0]}").get_data(as_text=True)
    assert "data-not-preference" in gap and "保留成歷史紀錄" in gap
    # 後端擋：送導師審、產生 Word、打包 ZIP、寄出打包、產生自傳
    assert client.post(f"/student/targets/{ids[0]}/review").status_code == 403
    assert client.get(f"/student/targets/{ids[0]}/package.docx").status_code == 403
    assert client.get(f"/student/targets/{ids[0]}/package.zip").status_code == 403
    assert client.post(f"/student/targets/{ids[0]}/package/send", data={"to": "school"}).status_code == 403
    assert client.post("/student/autobiography/generate", data={"program_id": ids[0]}).status_code == 403
    with app.app_context():
        assert PackageReview.query.filter_by(rule_version_id=ids[0]).count() == 1
    # 志願序裡的學校照常可以下載 Word
    assert client.get(f"/student/targets/{ids[1]}/package.docx").status_code == 200


def test_removing_preference_shows_history_message(app):
    client = login(app)
    ids = _programs(app, 1)
    client.post("/student/targets", data={"program_id": ids[0]})
    response = client.post(f"/student/targets/{ids[0]}/remove", follow_redirects=True)
    assert "不能再送導師審" in response.get_data(as_text=True)


def test_teacher_statistics_count_preferences_only(app):
    from app.routes.main import _target_statistics
    from app.services.teacher_export import build_class_overview_rows
    from app.services import meeting_stats, target_preferences
    client = login(app)
    ids = _programs(app, 3)
    client.post("/student/targets", data={"program_id": ids[0]})
    client.post("/student/targets", data={"program_id": ids[1], "list": "favorite"})
    client.post("/student/targets", data={"program_id": ids[2], "list": "favorite"})
    with app.app_context():
        stu = User.query.filter_by(username="stu").one()
        rows = build_class_overview_rows([stu])
        assert [p.id for p in rows[0]["targets"]] == [ids[0]] and rows[0]["favorite_count"] == 2
        assert [s["school"] for s in _target_statistics(rows)] == ["測試學校0"]
        assert [row for row, _ in target_preferences.display_rows(stu)][0].rule_version_id == ids[0]
        assert len(target_preferences.display_rows(stu)) == 1
        facts = meeting_stats._facts(stu, target_preferences.current_program_ids())
        assert facts is not None


def test_two_pages_have_switch_buttons(app):
    client = login(app)
    prefs = client.get("/student/preferences").get_data(as_text=True)
    favs = client.get("/student/favorites").get_data(as_text=True)
    for page in (prefs, favs):
        assert "data-list-switch" in page
        assert 'href="/student/preferences"' in page and 'href="/student/favorites"' in page
    assert 'href="/student/preferences" aria-current="page"' in prefs
    assert 'href="/student/favorites" aria-current="page"' in favs
    # 說明 5 所是系統規則，不是簡章規定
    assert "不是簡章規定" in prefs and "不是簡章規定" in favs


def test_find_page_cards_offer_preference_and_favorite(app):
    client = login(app)
    ids = _programs(app, 1)
    page = client.get(f"/student/targets?program_id={ids[0]}").get_data(as_text=True)
    assert "加入志願序" in page and "♡ 加入收藏" in page and "設為目標校系" not in page


def test_split_over_limit_moves_extra_to_favorites(app):
    from app.services import target_preferences
    ids = _programs(app, 7)
    with app.app_context():
        stu = User.query.filter_by(username="stu").one()
        db.session.add_all([StudentTarget(student_id=stu.id, rule_version_id=pid, preference_rank=index)
                            for index, pid in enumerate(ids, start=1)])
        db.session.commit()
        assert target_preferences.split_over_limit(stu) == 2
        db.session.commit()
    rows = _rows(app)
    assert [rows[pid] for pid in ids] == [(False, 1), (False, 2), (False, 3), (False, 4), (False, 5),
                                          (True, None), (True, None)]


def test_migration_adds_column_and_splits_over_limit(tmp_path):
    """資料庫遷移 k20261202a01：加 is_favorite；超過 5 所的二技目標，前 5 所留志願序，其餘改收藏（僅為測試資料）。"""
    from sqlalchemy import inspect, text

    from app import create_app
    database_path = tmp_path / "favorites-migration.db"
    migrated = create_app({"SQLALCHEMY_DATABASE_URI": f"sqlite:///{database_path}", "TESTING": True})
    runner = migrated.test_cli_runner()
    assert runner.invoke(args=["db", "upgrade", "j20261129a01"]).exit_code == 0
    with migrated.app_context():
        columns = {c["name"]: c for c in inspect(db.engine).get_columns("admission_rule_versions")}
        required = [name for name, c in columns.items()
                    if not c["nullable"] and c.get("default") is None and name != "id"]
        with db.engine.begin() as connection:
            for index in range(7):
                values = {"program_code": f"MIG-{index}", "admission_year": 115, "school_name": f"測試學校{index}",
                          "department_name": "資訊管理系", "admission_category": "日間部申請入學",
                          "status": "published"}
                for name in required:
                    values.setdefault(name, "x" if "CHAR" in str(columns[name]["type"]).upper()
                                      or "TEXT" in str(columns[name]["type"]).upper() else 0)
                names = ", ".join(values)
                marks = ", ".join(f":{key}" for key in values)
                connection.execute(text(f"INSERT INTO admission_rule_versions ({names}) VALUES ({marks})"), values)
            ids = [row[0] for row in connection.execute(text(
                "SELECT id FROM admission_rule_versions WHERE program_code LIKE 'MIG-%' ORDER BY id"))]
            for rank, pid in enumerate(ids, start=1):
                connection.execute(text("INSERT INTO student_targets (student_id, rule_version_id, selected_at, "
                                        "preference_rank) VALUES (900, :pid, '2026-01-01', :rank)"),
                                   {"pid": pid, "rank": rank})
        db.engine.dispose()
    assert runner.invoke(args=["db", "upgrade"]).exit_code == 0
    with migrated.app_context():
        with db.engine.connect() as connection:
            got = [tuple(row) for row in connection.execute(text(
                "SELECT is_favorite, preference_rank FROM student_targets ORDER BY rule_version_id"))]
        db.engine.dispose()
    assert got == [(0, 1), (0, 2), (0, 3), (0, 4), (0, 5), (1, None), (1, None)]
    assert runner.invoke(args=["db", "downgrade", "j20261129a01"]).exit_code == 0
    with migrated.app_context():
        assert "is_favorite" not in {c["name"] for c in inspect(db.engine).get_columns("student_targets")}
        db.engine.dispose()
