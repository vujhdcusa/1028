"""二技找學校篩選連動（2026-12-02 使用者錄影：關鍵字＋國立＋北部，學校選單仍列幾十所「（0）」）。僅為測試資料。

伺服器保底：網址帶著互相矛盾的地區、學校、單一校系、關鍵字時，下一層改回「全部」並在篩選區說明；
「直接找一個校系」的選項帶 data-p-* 給 filter-cascade.js 即時縮小。
"""
import html
import re
from datetime import date
from pathlib import Path

import pytest

from app import create_app
from app.extensions import db
from app.models import AdmissionProgram, StudentProfile, User
from app.services import school_directory
from app.services.admission_service import import_seed_programs
from app.services.journey_service import academic_year_of

CONTENT = Path(__file__).resolve().parents[1] / "app" / "content"
NTUNHS = "國立臺北護理健康大學"   # 北部
NKUST = "國立高雄科技大學"         # 南部


@pytest.fixture()
def client(tmp_path):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "UPLOAD_FOLDER": str(tmp_path)})
    with app.app_context():
        db.create_all()
        import_seed_programs()
        import_seed_programs(CONTENT / "admission_demo_national_116.csv")
        import_seed_programs(CONTENT / "admission_demo_night_private_115.csv")
        import_seed_programs(CONTENT / "admission_demo_dayapply_115.csv")
        school_directory.import_defaults()
        user = User(username="stu", display_name="測試學生", role="student")
        user.set_password("pw")
        db.session.add(user)
        db.session.flush()
        db.session.add(StudentProfile(user_id=user.id, student_no="113534999", class_name="資管科三甲",
                                      admission_year=academic_year_of(date.today()) - 2))
        db.session.commit()
        client = app.test_client()
        client.post("/login", data={"username": "stu", "password": "pw"})
        client.ids = {name: [p.id for p in AdmissionProgram.query.filter_by(school_name=name, status="published")]
                      for name in (NTUNHS, NKUST)}
        yield client


def page(client, **args):
    return html.unescape(client.get("/student/targets", query_string={"track": "twotech", **args}).get_data(as_text=True))


def note(text):
    match = re.search(r'<p class="small filter-cascade__note" data-explorer-note[^>]*>([^<]*)</p>', text)
    return match.group(1) if match else None


def selected(text, name):
    block = re.search(rf'<select name="{name}"[^>]*>(.*?)</select>', text, re.S).group(1)
    match = re.search(r'<option value="([^"]*)"[^>]*\sselected', block)
    return match.group(1) if match else ""


def test_school_outside_region_is_reset_with_note(client):
    text = page(client, region="北部", school=NKUST)
    assert selected(text, "school") == ""
    assert selected(text, "region") == "北部"
    assert note(text) == f"學校已改回「全部」：「{NKUST}」不在「北部」裡。"


def test_recording_case_keyword_ownership_region_stays_consistent(client):
    # 使用者錄影的網址：關鍵字＋國立＋北部，三個條件不矛盾 → 不改、不說明，北護的校系都在
    text = page(client, q=NTUNHS, ownership="國立", region="北部")
    assert note(text) in ("", None)
    assert selected(text, "region") == "北部"
    assert f'data-school="{NTUNHS}"' in text


def test_region_contradicting_keyword_is_reset(client):
    text = page(client, q=NTUNHS, region="南部")
    assert selected(text, "region") == ""
    assert "地區已改回「全部」：「南部」不在「關鍵字 " + NTUNHS + " 找到的校系」裡。" == note(text)


def test_program_contradicting_keyword_or_school_is_reset(client):
    pid = client.ids[NKUST][0]
    text = page(client, q=NTUNHS, program_id=pid)
    assert selected(text, "program_id") == ""
    assert note(text).startswith("直接找一個校系已改回「全部」：「國立高雄科技大學")
    text = page(client, school=NTUNHS, program_id=pid)
    assert selected(text, "program_id") == ""
    assert "直接找一個校系已改回「全部」" in note(text)
    # 不矛盾的組合照舊
    ok = client.ids[NTUNHS][0]
    text = page(client, school=NTUNHS, program_id=ok)
    assert selected(text, "program_id") == str(ok) and note(text) in ("", None)


def test_program_menu_lists_only_keyword_matches_with_cascade_attributes(client):
    text = page(client, q=NTUNHS)
    block = re.search(r'<select name="program_id"([^>]*)>(.*?)</select>', text, re.S)
    assert 'data-cascade-parent="region school' in block.group(1)
    options = re.findall(r'<option value="(\d+)"([^>]*)>', block.group(2))
    assert options and {int(v) for v, _ in options} <= set(client.ids[NTUNHS])  # 只列二技分頁裡北護的校系
    assert all(f'data-p-school="{NTUNHS}"' in attrs and 'data-p-region="北部"' in attrs and 'data-p-ownership="國立"' in attrs
               for _, attrs in options)


def test_zero_result_message_names_the_conditions(client):
    text = page(client, q="不存在的科系名稱")
    assert "關鍵字「不存在的科系名稱」" in text and "找不到校系" in text
    text = page(client)
    assert "data-filter-empty-why" in text


# ---------- 推薦排序（student_matching.html） ----------

def _matching_options(client):
    from app.models import MatchFilterOption
    with client.application.app_context():
        db.session.add_all([
            MatchFilterOption(category="level", label="插大（僅為測試資料）", value="插大（轉學考）", sort_order=1),
            MatchFilterOption(category="department", label="資管", value="資訊管理", sort_order=1),
            MatchFilterOption(category="department", label="不存在科系（僅為測試資料）", value="不存在的科系", sort_order=2),
        ])
        db.session.commit()


def matching(client, **args):
    return html.unescape(client.get("/student/matching", query_string={"track": "twotech", **args}).get_data(as_text=True))


def test_matching_resets_option_that_has_no_programs_in_track(client):
    _matching_options(client)
    text = matching(client, level="插大（轉學考）")
    assert "學制已改回「全部」：「插大（僅為測試資料）」不在「二技分頁」裡。" in text
    assert 'value="插大（轉學考）" selected' not in text


def test_matching_hides_zero_count_options_and_explains_empty_result(client):
    _matching_options(client)
    text = matching(client)
    assert re.search(r'<option value="資訊管理">資管（\d+）</option>', text)
    assert "不存在科系" not in text   # 0 筆的選項不列
    text = matching(client, q="不存在的學校名稱")
    assert "data-match-empty" in text and "拿掉關鍵字「不存在的學校名稱」" in text


def test_school_with_foundation_prefix_is_listed_under_program_name():
    """12-02 使用者：北部（43）但學校選單加起來只有 36。簡章寫法人全名（長庚學校財團法人長庚科技大學），
    名錄寫短名，學校選項的值用短名，排行列的 data-school 用全名，算出 0 筆被藏起來。選項的值要用簡章上的校名。"""
    from app.services import school_directory

    class P:  # 只需要 school_name
        def __init__(self, name):
            self.school_name = name

    class S:
        name, latitude, longitude, region = "長庚科技大學", 25.03, 121.39, "北部"
        city = website_url = admission_url = checked_on = None
        department_links = []

    points = school_directory.map_points([P("長庚學校財團法人長庚科技大學")], {"長庚學校財團法人長庚科技大學": S()})
    assert points[0]["name"] == "長庚學校財團法人長庚科技大學"
    assert points[0]["school"].name == "長庚科技大學"
