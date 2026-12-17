"""11-27 目標校系頁：地圖／清單大入口、日間部／進修部快速篩選、統測時間提醒。"""
from datetime import date

from app.services.pathways import tcte_notice
from app.services.upkeep_values import exam_dates

APPLY_START, APPLY_END, EXAM = (exam_dates("two")[key] for key in ("start", "end", "exam"))


def test_tcte_notice_phases():
    # 12-02 最終走查：二技頁提醒改用二技統測日期（簡章第 I 頁：報名 115.11.30～12.07、考試 116.04.25），原本誤用四技二專的日期
    before = tcte_notice(date(2026, 11, 27))
    assert before["phase"] == "報名還有 3 天開始" and not before["urgent"]
    during = tcte_notice(APPLY_START)
    assert during["urgent"] and "截止" in during["phase"]
    assert tcte_notice(date(2026, 12, 2))["phase"] == "報名中，5 天後截止"
    after_apply = tcte_notice(date(2027, 1, 4))
    assert after_apply["phase"].startswith("距離考試還有") and not after_apply["urgent"]
    assert tcte_notice(EXAM) is not None
    assert tcte_notice(date(2027, 4, 26)) is None
    assert (APPLY_START, APPLY_END, EXAM) == (date(2026, 11, 30), date(2026, 12, 7), date(2027, 4, 25))


import pytest

from app import create_app
from app.extensions import db
from app.models import StudentProfile, User
from app.services import school_directory as directory
from app.services.admission_service import import_seed_programs
from app.services.journey_service import academic_year_of


@pytest.fixture()
def client(tmp_path):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "UPLOAD_FOLDER": str(tmp_path)})
    with app.app_context():
        db.create_all()
        import_seed_programs()
        directory.import_defaults()
        user = User(username="stu", display_name="stu", role="student")
        user.set_password("pw")
        db.session.add(user)
        db.session.flush()
        db.session.add(StudentProfile(user_id=user.id, student_no="113534999", class_name="資管科三甲",
                                      admission_year=academic_year_of(date.today()) - 2))
        db.session.commit()
    client = app.test_client()
    client.post("/login", data={"username": "stu", "password": "pw"})
    return client


def test_targets_page_has_big_map_and_list_entries_in_tour(client):
    page = client.get("/student/targets?track=twotech").get_data(as_text=True)
    assert 'class="target-find mb-1" aria-label="找學校" data-tour=' in page
    assert "用地圖找學校" in page and "看全部校系清單" in page
    assert "view=map#target-explorer-title" in page
    assert ">找學校</button>" in page
    # 清單／地圖切換在篩選表單之前
    assert page.index("data-target-view-switch") < page.index('data-feature-id="student-targets-filter"')


def test_session_filter_is_visible_without_opening_advanced(client):
    page = client.get("/student/targets?track=twotech").get_data(as_text=True)
    advanced = page.index('class="target-filter__advanced"')
    group = 'class="target-filter__session" role="group"'
    if group in page:
        assert page.index(group) < advanced
        assert 'data-session-pick="日間部"' in page
    else:  # 資料只有一種班別時，直接寫出來
        assert page.index("班別：目前收錄的") < advanced


def test_transfer_night_rows_have_official_sources():
    """11-27 補插大進修部資料：每一筆都要有官方簡章網址、出處頁碼與查詢日期，且會被判成進修部。"""
    import csv
    from types import SimpleNamespace

    from app.services.target_filters import session_of
    from app.services.transfer_exam import TRANSFER_FILE
    with open(TRANSFER_FILE, encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    night = [row for row in rows if "進修部" in row["科系"]]
    assert {row["志願代碼"] for row in night} >= {"TRF-NUTC-IM-N-2", "TRF-NUTC-CSIE-N-2"}
    for row in night:
        assert row["招生類別"] == "插大（轉學考）"
        assert row["簡章網址"].startswith("https://") and "頁" in row["出處"] and row["查詢日期"]
        program = SimpleNamespace(admission_category=row["招生類別"], department_name=row["科系"])
        assert session_of(program, row["招生類別"]) == "進修部"
