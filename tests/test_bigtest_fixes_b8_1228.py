"""12-28 大測試第 8 組的修正（F-18、F-19、S-05、E-13、F-02）。全部是合成資料，僅為測試資料；不連線。"""
import re
from pathlib import Path
from urllib.parse import unquote

from app.extensions import db
from app.models import LearningProfileOutput, StudentAdmissionResult, StudentProfile, SystemSetting, User
from app.services import assistant_permissions, package_uploads

from tests import test_admission_results as results_case
from tests import test_admission_stats_page as stats_case
from tests import test_grade_overview as overview_case
from tests import test_package_uploads as upload_case

setup = results_case.setup          # 主任、科助、導師、兩位學生（僅為測試資料）
stats_setup = stats_case.setup      # 八位合成學生的一屆（僅為測試資料）


# ---------- F-18 升學名冊檔名與延畢生班級 ----------
def test_f18_roster_file_name_has_cohort_and_date_and_deferred_class(stats_setup):
    app, ids = stats_setup
    with app.app_context():
        late = User(username="late1", display_name="測試延畢生（僅為測試資料）", role="student")
        late.set_password("pw")
        db.session.add(late)
        db.session.flush()
        db.session.add(StudentProfile(user_id=late.id, student_no="110534901", class_name=None, admission_year=110,
                                      deferred_graduation=True))
        db.session.add(StudentAdmissionResult(student_id=late.id, school_name=stats_case.NATIONAL, department_name="資訊管理系",
                                              channel="甄選入學", result="admitted", enrolled=True))
        db.session.commit()
    chief = stats_case.login(app, "chief")
    names = {}
    for year in (111, 110):
        response = chief.get(f"/staff/admission-results?cohort={year}&format=csv")
        assert response.status_code == 200
        header = response.headers["Content-Disposition"]
        names[year] = unquote(header.split("filename*=UTF-8''")[1])
        assert re.fullmatch(rf"升學名冊_{year}學年度入學_\d{{8}}\.csv", names[year])
        header.encode("latin-1")                                     # 標頭本身只有英數，伺服器送得出去
    assert names[111] != names[110]                                  # 兩屆下載下來不會互相蓋掉
    rows = chief.get("/staff/admission-results?cohort=110&format=csv").get_data(as_text=True).splitlines()
    assert rows[1].startswith("延畢,110534901,")                      # 延畢生的班級欄不是空的
    rows = chief.get("/staff/admission-results?cohort=111&format=csv").get_data(as_text=True).splitlines()
    assert rows[1].startswith("測試甲班,")                            # 有班級的照舊
    teacher = stats_case.login(app, "t1").get("/teacher/admission-results?format=csv")
    name = unquote(teacher.headers["Content-Disposition"].split("filename*=UTF-8''")[1])
    assert re.fullmatch(r"升學名冊_\d{8}\.csv", name)                 # 導師端沒有屆別，只帶日期，不會出現 None


# ---------- F-19 填錯時保留已填內容；沒有內容不說「存好了」 ----------
FILLED = {"new_school": "國立測試科技大學", "new_department": "資訊管理系", "new_channel": "聯合登記分發",
          "new_result": "waitlist", "new_rank": "abc", "new_promoted": "1", "outcome_kind": "work", "outcome_note": "測試公司 助理"}


def _field(page, name):
    return re.search(rf'<input[^>]*name="{name}"[^>]*>', page).group(0)


def test_f19_wrong_rank_keeps_everything_typed_for_all_three_roles(setup):
    app, ids = setup
    for who, url in (("chief", f"/staff/students/{ids['s1']}/admission-results"),
                     ("t1", f"/teacher/students/{ids['s1']}/admission-results"), ("s1", "/student/admission-results")):
        response = results_case.login(app, who).post(url, data=FILLED)
        page = response.get_data(as_text=True)
        assert response.status_code == 400 and "備取名次請填 1 到 99" in page
        for name in ("new_school", "new_department", "new_channel", "new_rank", "outcome_note"):
            assert f'value="{FILLED[name]}"' in _field(page, name), (who, name)
        assert re.search(r'name="new_result" value="waitlist" checked', page), who
        assert not re.search(r'name="new_result" value="admitted" checked', page)
        assert "checked" in _field(page, "new_promoted")
        assert re.search(r'<option value="work" selected>', page), who
    with app.app_context():
        assert StudentAdmissionResult.query.count() == 0             # 填錯的那一次什麼都沒存


def test_f19_get_page_is_unchanged_and_shows_saved_values(setup):
    app, ids = setup
    client = results_case.login(app, "s1")
    page = client.get("/student/admission-results").get_data(as_text=True)
    assert 'value=""' in _field(page, "new_school") and "checked" not in _field(page, "new_promoted")
    client.post("/student/admission-results", data=dict(FILLED, new_rank="3"))
    page = client.get("/student/admission-results").get_data(as_text=True)
    assert 'value=""' in _field(page, "new_school")                  # 存好之後「自己加學校」那一列是空的，可以再加下一所
    assert 'value="測試公司 助理"' in _field(page, "outcome_note") and '<option value="work" selected>' in page
    assert re.search(r'name="rank_r\d+"[^>]*value="3"', page)


def test_f19_empty_submit_does_not_say_saved(setup):
    app, ids = setup
    chief = results_case.login(app, "chief")
    url = f"/staff/students/{ids['s1']}/admission-results"
    page = chief.post(url, data={}, follow_redirects=True).get_data(as_text=True)
    assert "沒有新的內容要存。" in page and "放榜結果存好了。" not in page
    with app.app_context():
        assert StudentAdmissionResult.query.count() == 0             # 空白送出沒有留下任何「已核對」的紀錄，學生之後照樣能填
    student = results_case.login(app, "s1")
    assert "沒有新的內容要存。" in student.post("/student/admission-results", data={}, follow_redirects=True).get_data(as_text=True)
    page = student.post("/student/admission-results", data=results_case.NEW, follow_redirects=True).get_data(as_text=True)
    assert "放榜結果存好了。" in page                                 # 真的有存的照舊


# ---------- S-05 同一份備審連續送只留一筆 ----------
def test_s05_same_file_sent_again_within_a_minute_keeps_one_row(tmp_path, monkeypatch):
    from app.routes import student as student_routes
    app = upload_case._make_app(tmp_path)
    first, second, _ = upload_case._ids(app)
    held = []
    monkeypatch.setattr(student_routes, "_hold_submit_lock", lambda user_id, _real=student_routes._hold_submit_lock:
                        (held.append(user_id), _real(user_id))[1])
    client = upload_case._client(app, "fake-stu")
    assert "uploaded=ok" in upload_case._post(client, first, upload_case.FAKE_DOCX, "dbl.docx").headers["Location"]
    for _ in range(5):                                               # 連點五次
        assert "uploaded=same" in upload_case._post(client, first, upload_case.FAKE_DOCX, "dbl.docx").headers["Location"]
    rows = upload_case._rows(app)
    assert len(rows) == 1 and len(rows[0][1]["sha256"]) == 64
    assert len(held) == 6                                            # 每一次送出都先排隊（同一位學生同時送不會一起通過檢查）
    folder = tmp_path / "package-uploads"
    assert len([p for p in folder.rglob("*.docx")]) == 1             # 沒收下的那幾份檔案也沒有留在硬碟
    page = client.get(f"/student/targets/{first}?uploaded=same").get_data(as_text=True)
    assert "這份剛剛已經傳過了" in page and "沒有上傳成功" not in page
    # 不一樣的才另存：改了檔名、換了校系、內容不同
    assert "uploaded=ok" in upload_case._post(client, first, upload_case.FAKE_DOCX, "第二版.docx").headers["Location"]
    assert "uploaded=ok" in upload_case._post(client, second, upload_case.FAKE_DOCX, "dbl.docx").headers["Location"]
    other = upload_case._docx("改過的備審", "僅為測試資料")
    assert "uploaded=ok" in upload_case._post(client, first, other, "dbl.docx").headers["Location"]
    assert len(upload_case._rows(app)) == 4


def test_s05_same_file_after_a_minute_is_saved_again(tmp_path):
    from datetime import timedelta
    app = upload_case._make_app(tmp_path)
    first, _, _ = upload_case._ids(app)
    client = upload_case._client(app, "fake-stu")
    upload_case._post(client, first, upload_case.FAKE_DOCX, "dbl.docx")
    with app.app_context():
        row = LearningProfileOutput.query.filter_by(output_type=package_uploads.OUTPUT_TYPE).one()
        row.created_at = row.created_at - timedelta(seconds=61)
        db.session.commit()
    assert "uploaded=ok" in upload_case._post(client, first, upload_case.FAKE_DOCX, "dbl.docx").headers["Location"]
    assert len(upload_case._rows(app)) == 2


# ---------- E-13 手機寬度不顯示被截斷的提示 ----------
def test_e13_zoom_hint_is_hidden_on_phone_width():
    css = (Path(__file__).resolve().parents[1] / "app" / "static" / "css" / "resume-zoom.css").read_text(encoding="utf-8")
    block = re.search(r"@media \(max-width: 600px\) \{(.*?)\n\}", css, re.S).group(1)
    assert re.search(r"\.rz-zoom-bar__hint \{ display: none; \}", block)


# ---------- F-02 科助沒有「查看達成率與預警」時不出現連結 ----------
def test_f02_meeting_link_follows_the_assistant_switch():
    app = overview_case.make_app()
    with app.app_context():
        for name, title in (("asst", "科助"), ("chief", "主任")):
            user = User(username=name, display_name=f"測試{title}（僅為測試資料）", role="staff", job_title=title)
            user.set_password("pw")
            db.session.add(user)
        db.session.commit()
    assert "data-meeting-link" in overview_case._page(app, "asst")    # 開著的時候照舊有
    with app.app_context():
        db.session.add(SystemSetting(key=assistant_permissions.KEY_PREFIX + "meeting_view", value="0"))
        db.session.commit()
    assert "data-meeting-link" not in overview_case._page(app, "asst")
    assert "data-meeting-link" in overview_case._page(app, "chief")   # 主任不受開關影響
