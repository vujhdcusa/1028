"""12-28 大測試剩下的小瑕疵（nitF 組，主任與科助端）：
F-05 轉學生頁沒有確認權限時不再叫人按「確認」、F-06 操作說明不連到被關掉的頁、F-22 成功訊息不從網址讀、
F-23 公告清單的返回連結與空清單文字、F-27 學生詳細頁的年級寫法與不採計證照的原因、
F-28 各班證照張數合計的「還差」、F-30 延畢生不用指派導師的說明。全部是假資料，僅為測試資料。"""
import json
from datetime import date

import pytest
from flask import get_template_attribute

from app.extensions import db
from app.models import CredentialRecord, StudentProfile, TransferCreditRecord, User
from app.services import credential_class_stats as stats, menu_guide
from app.services.journey_service import academic_year_of

YEAR = academic_year_of(date.today())


@pytest.fixture
def setup():
    from tests.test_assistant_permissions import setup as _setup
    return _setup.__wrapped__()


def login(app, name):
    from tests.test_assistant_permissions import login as _login
    return _login(app, name)


def turn_off(app, *keys):
    from tests.test_assistant_permissions import turn_off as _off
    _off(app, *keys)


def add_student(no, class_name=None, certs=(), deferred=False, transfer=False):
    user = User(username=no, display_name=f"測試學生{no}（僅為測試資料）", role="student")
    user.set_password("pw")
    db.session.add(user)
    db.session.flush()
    db.session.add(StudentProfile(user_id=user.id, student_no=no, class_name=class_name, admission_year=YEAR - 1,
                                  deferred_graduation=deferred))
    for name, level in certs:
        db.session.add(CredentialRecord(student_id=user.id, credential_name=name, level=level, confirmation_status="confirmed"))
    if transfer:
        db.session.add(TransferCreditRecord(student_id=user.id, status="submitted"))
    db.session.commit()
    return user.id


# ---------- F-05 ----------
def test_transfer_page_stops_saying_press_confirm_when_switch_is_off(setup):
    with setup.app_context():
        add_student("F05A", "五資二甲", transfer=True)
    page = login(setup, "assist").get("/staff/transfer-students").get_data(as_text=True)
    assert "按「確認」表示已核對" in page and "<th>確認</th>" in page          # 有權限：照舊
    turn_off(setup, "transfer_credit")
    page = login(setup, "assist").get("/staff/transfer-students").get_data(as_text=True)
    assert "按「確認」表示已核對" not in page and "<th>確認</th>" not in page
    assert "<th>確認狀態</th>" in page and "data-not-confirmed" in page       # 欄位不是空的：寫「還沒確認」
    assert "由主任確認" in page and 'value="1">確認</button>' not in page
    chief = login(setup, "chief").get("/staff/transfer-students").get_data(as_text=True)
    assert "按「確認」表示已核對" in chief and 'value="1">確認</button>' in chief   # 主任不受開關影響


# ---------- F-06 ----------
GUIDE_ROWS = [
    {"role": "staff", "no": 1, "group": "開始", "label": "工作台", "href": "/staff/dashboard", "title": "工作台", "hints": [], "gif": "staff/01.gif"},
    {"role": "staff", "no": 2, "group": "學生資料", "label": "年級總覽", "href": "/grade-overview", "title": "年級總覽", "hints": [], "gif": "staff/02.gif"},
    {"role": "staff", "no": 3, "group": "學生資料", "label": "達成率與預警", "href": "/staff/meeting", "title": "達成率", "hints": [], "gif": "staff/03.gif"},
    {"role": "staff", "no": 4, "group": "學生資料", "label": "全年級學生", "href": "/staff/students", "title": "全年級", "hints": [], "gif": "staff/04.gif"},
    {"role": "staff", "no": 5, "group": "學生資料", "label": "轉科案件", "href": "/staff/transfer-reviews", "title": "轉科", "hints": [], "gif": "staff/05.gif"},
    {"role": "chief", "no": 1, "group": "學生資料", "label": "年級總覽", "href": "/grade-overview", "title": "年級總覽", "hints": [], "gif": "chief/01.gif"},
]


def test_guide_page_does_not_link_to_pages_the_chief_closed(setup, tmp_path, monkeypatch):
    (tmp_path / "manifest.json").write_text(json.dumps(GUIDE_ROWS, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(menu_guide, "GUIDE_DIR", tmp_path)
    menu_guide._cache.clear()
    closed = ("/grade-overview", "/staff/meeting", "/staff/students", "/staff/transfer-reviews")
    page = login(setup, "assist").get("/guide").get_data(as_text=True)
    assert all(f'href="{url}">打開這一頁' in page for url in closed) and "data-guide-closed" not in page   # 全開：照舊
    turn_off(setup, "grade_overview", "meeting_view", "student_view", "transfer_review")
    client = login(setup, "assist")
    page = client.get("/guide").get_data(as_text=True)
    assert not any(f'href="{url}">打開這一頁' in page for url in closed)
    assert page.count("data-guide-closed") == 4 and "要用請找主任" in page
    assert 'href="/staff/dashboard">打開這一頁' in page                       # 沒關的照樣有連結
    for url in closed:                                                        # 確認這四頁真的是 403（不是亂藏）
        assert client.get(url).status_code == 403
    chief = login(setup, "chief").get("/guide").get_data(as_text=True)
    assert 'href="/grade-overview">打開這一頁' in chief and "data-guide-closed" not in chief
    menu_guide._cache.clear()


# ---------- F-22 ----------
FAKE = "假的系統訊息（僅為測試資料）"


def test_messages_no_longer_come_from_the_url(setup):
    chief = login(setup, "chief")
    for url in ("/staff/announcements", "/staff/assistant-permissions", "/staff/teacher-permissions"):
        for key in ("message", "error"):
            response = chief.get(url, query_string={key: FAKE})
            assert response.status_code == 200 and FAKE not in response.get_data(as_text=True), (url, key)
    with setup.app_context():
        student_id = add_student("F22A", "五資二甲")
    page = chief.get(f"/staff/students/{student_id}/admission-results", query_string={"message": FAKE})
    assert page.status_code == 200 and FAKE not in page.get_data(as_text=True)


def test_saved_message_shows_once_then_is_gone(setup):
    chief = login(setup, "chief")
    response = chief.post("/staff/assistant-permissions", data={})          # 全部沒勾＝全部關掉
    assert response.status_code == 302 and response.headers["Location"].endswith("/staff/assistant-permissions")
    assert "message=" not in response.headers["Location"]
    first = chief.get("/staff/assistant-permissions").get_data(as_text=True)
    assert "data-perm-message" in first and "已更新" in first
    again = chief.get("/staff/assistant-permissions").get_data(as_text=True)   # 重新整理：不再出現
    assert "data-perm-message" not in again
    # 公告：存草稿後回清單顯示一次
    created = chief.post("/staff/announcements/new", data={"title": "測試公告（僅為測試資料）", "body": "內容", "audience": ["student"]})
    assert created.status_code == 302
    saved = chief.post(created.headers["Location"], data={"title": "測試公告（僅為測試資料）", "body": "內容",
                                                          "audience": ["student"], "action": "save"})
    assert saved.status_code == 302 and saved.headers["Location"].endswith("/staff/announcements")
    assert "已存草稿「測試公告（僅為測試資料）」" in chief.get("/staff/announcements").get_data(as_text=True)
    assert "已存草稿「" not in chief.get("/staff/announcements").get_data(as_text=True)


# ---------- F-23 ----------
def test_announcement_back_link_and_empty_text(setup):
    chief = login(setup, "chief").get("/staff/announcements").get_data(as_text=True)
    assert "← 主任工作台" in chief and "← 科辦工作台" not in chief
    assert "← 主任工作台" in login(setup, "vice").get("/staff/announcements").get_data(as_text=True)
    assist = login(setup, "assist").get("/staff/announcements").get_data(as_text=True)
    assert "← 科辦工作台" in assist                                           # 科助的首頁標題是「科辦工作台」
    for text in ("還沒有草稿。", "還沒有已發布的公告。", "還沒有下架的公告。"):
        assert text in chief
    assert ">沒有。<" not in chief


# ---------- F-27 ----------
def test_course_year_is_written_as_grade_with_school_year(setup):
    with setup.app_context():
        year_text = get_template_attribute("partials/course_year.html", "year_text")
        assert str(year_text(2, 113)).strip() == "專二（114）"      # 存年級
        assert str(year_text(114, 113)).strip() == "專二（114）"    # 存民國學年度：寫法一樣
        assert str(year_text(3, None)).strip() == "專三"
        assert str(year_text(114, None)).strip() == "114 學年度"
        assert str(year_text(None, 113)).strip() == "—"


def test_detail_page_says_which_credentials_are_not_counted(setup):
    with setup.app_context():
        student_id = add_student("F27A", "五資二甲", certs=[("電腦軟體應用", "丙級"), ("測試用不採計證照（僅為測試資料）", "")])
        from app.services import graduation_check_service
        status = graduation_check_service.certificate_status(db.session.get(User, student_id))
        assert status["counted_count"] == 1                                    # 前提：兩張只採計一張
    page = login(setup, "chief").get(f"/staff/students/{student_id}").get_data(as_text=True)
    assert "<th>年級（學年度）</th>" in page and "<th>學年</th>" not in page
    assert "data-cert-uncounted data-no-tip" in page and "畢業門檻採計其中 1 張" in page   # data-no-tip：不要被收進「?」說明裡
    assert "不在實施要點採計範圍" in page and "測試用不採計證照" in page
    with setup.app_context():
        other_id = add_student("F27B", "五資二甲", certs=[("電腦軟體應用", "丙級")])
    assert "data-cert-uncounted" not in login(setup, "chief").get(f"/staff/students/{other_id}").get_data(as_text=True)


# ---------- F-28 ----------
def test_total_short_is_the_sum_of_each_class(setup):
    with setup.app_context():
        for index in range(5):      # 5 人，八成＝4；5 張都有 → 多 1 張
            add_student(f"P{index}", "五資五甲", [("電腦軟體應用丙級", "丙級")])
        for index in range(5):      # 5 人，八成＝4；只有 1 張 → 還差 3 張
            add_student(f"Q{index}", "五資一甲", [("電腦軟體應用丙級", "丙級")] if index < 1 else [])
        data = stats.build()
        total = next(item for item in data["total"]["cells"] if item["key"] == "soft_c")
        assert (total["got"], total["target"], total["short"]) == (6, 8, 3)     # 不是 8 − 6 = 2
        manual = next(item for item in data["total"]["cells"] if item["key"] == "acct_manual_c")
        assert manual["target"] is None and manual["short"] == 0
        assert any("各班還差的張數加起來" in line for line in stats.RULES)
    page = login(setup, "chief").get("/staff/credential-classes").get_data(as_text=True)
    assert 'data-total-short="3"' in page and "各班還差共 3 張" in page
    assert "合計列的「還差」是各班還差的張數相加" in page
    print_css = page.split("@media print", 1)[1].split("</style>", 1)[0]
    hidden = next(line for line in print_css.splitlines() if "cert-actions" in line and "display: none" in line)
    assert ".cert-legend" not in hidden and ".cert-rules" in hidden            # 列印版留圖例，其他照舊不印


# ---------- F-30 ----------
def test_assigning_deferred_class_explains_who_follows_them(setup):
    with setup.app_context():
        teacher_id = User.query.filter_by(username="t1").one().id
    chief = login(setup, "chief")
    for name in ("延畢", "延畢生"):
        response = chief.post("/staff/classes", data={"teacher_id": teacher_id, "class_name": name})
        html = response.get_data(as_text=True)
        assert response.status_code == 400
        assert "延畢生不掛班、沒有導師，不用在這裡指派" in html and "目前沒有學生，請從清單挑現有班級" not in html
    assert "data-deferred-no-advisor" in chief.get("/staff/classes").get_data(as_text=True)


# ---------- F-29 ----------
def test_grade_and_class_mismatch_is_said_on_the_page(setup):
    """專五配五資一孝：12-02 的決定是班級改回全部並寫出來，不是安靜丟掉；這裡鎖住那句提示。"""
    with setup.app_context():
        add_student("F29A", "五資一孝")
    page = login(setup, "chief").get("/staff/students", query_string={"grade": 5, "class_name": "五資一孝"}).get_data(as_text=True)
    assert "班級已改回「全部」" in page and "五資一孝" in page


def test_new_notes_are_not_hidden_in_the_tip_button():
    """這兩句太長會被 components.js 收進「?」，畫面上就看不到，所以要帶 data-no-tip。"""
    from pathlib import Path
    root = Path(__file__).resolve().parents[1] / "app" / "templates"
    assert "data-no-tip data-empty-status" in (root / "admin_announcements.html").read_text(encoding="utf-8")
    assert "data-deferred-no-advisor data-no-tip" in (root / "admin_classes.html").read_text(encoding="utf-8")
