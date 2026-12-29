"""12-28 大測試剩下的導師端小瑕疵（代號 nitT）：T-04、T-09、T-10、T-11、T-12、T-14、T-15、T-16、T-18、T-21、T-23。

以下皆僅為測試資料。
"""
import pytest

import test_admission_results as results_tests
import test_teacher_comments_reminders as bio_tests
from app.extensions import db
from app.models import (AutobiographyComment, LearningProfileOutput, Notification, PackageReview,
                        StudentAdmissionResult)
from app.services import teacher_scope

client_for = bio_tests.client_for


def _plain(fixture):
    """拿到別的測試檔裡 fixture 的原函式，這裡重用同一份測試資料。"""
    for attr in ("__wrapped__", "_fixture_function"):
        if hasattr(fixture, attr):
            return getattr(fixture, attr)
    wrapped = getattr(fixture, "__pytest_wrapped__", None)
    return wrapped.obj if wrapped else fixture._get_wrapped_function()


@pytest.fixture
def bio():
    return _plain(bio_tests.setup)()


@pytest.fixture
def results(monkeypatch):
    return _plain(results_tests.setup)(monkeypatch)


def _pending_review(app, ids):
    client_for(app, "stu").post(f"/student/targets/{ids['im']}/review")
    with app.app_context():
        review = PackageReview.query.order_by(PackageReview.id.desc()).first()
        return review.id, review.snapshot_json["taken_at"]


# ---------- T-04：少帶段落欄位，不要把那幾段清空 ----------

def test_missing_paragraph_fields_keep_original_text(bio):
    app, ids = bio
    teacher = client_for(app, "teacher")
    url = f"/teacher/students/{ids['stu']}/autobiography/{ids['output']}/edit"
    assert teacher.post(url, data={"paragraph_0": "導師改過的第一段（測試資料）。"}).status_code == 302
    with app.app_context():
        latest = (LearningProfileOutput.query.filter_by(student_id=ids["stu"])
                  .order_by(LearningProfileOutput.id.desc()).first())
        texts = [p["text"] for p in latest.content_json["paragraphs"]]
    assert texts == ["導師改過的第一段（測試資料）。", "我想做系統分析（測試資料）。"]


# ---------- T-09：別班或不存在的學生，各頁同一句 ----------

def test_other_class_student_gets_one_consistent_message(bio):
    app, ids = bio
    other = client_for(app, "other")
    for url in (f"/teacher/students/{ids['stu']}", "/teacher/students/99999",
                f"/teacher/students/{ids['stu']}/admission-results", "/teacher/students/99999/admission-results",
                f"/teacher/students/{ids['stu']}/autobiography/versions/{ids['im']}"):
        response = other.get(url)
        assert response.status_code == 403, url
        assert "這位學生不在你帶的班級" in response.get_data(as_text=True), url


# ---------- T-10：網址編號打成一長串數字，當成找不到 ----------

def test_huge_id_in_url_is_not_found_instead_of_not_saved(bio):
    app, ids = bio
    response = client_for(app, "teacher").get("/teacher/students/99999999999999999999999")
    page = response.get_data(as_text=True)
    assert response.status_code == 404
    assert "找不到這一頁" in page and "資料沒有存" not in page


# ---------- T-11：建議裡的換行照原樣顯示 ----------

def test_review_comment_keeps_line_breaks(bio):
    app, ids = bio
    review_id, taken_at = _pending_review(app, ids)
    teacher = client_for(app, "teacher")
    teacher.post(f"/teacher/package-reviews/{review_id}",
                 data={"decision": "needs_revision", "comment": "第一點（測試資料）\n第二點（測試資料）", "taken_at": taken_at})
    page = teacher.get(f"/teacher/students/{ids['stu']}").get_data(as_text=True)
    assert 'style="white-space: pre-line" data-review-comment' in page
    assert "第一點（測試資料）\n第二點（測試資料）" in page.replace("\r\n", "\n")


def test_needs_revision_can_be_taken_back_and_resent(bio):
    app, ids = bio
    review_id, taken_at = _pending_review(app, ids)
    teacher = client_for(app, "teacher")
    url = f"/teacher/package-reviews/{review_id}"
    teacher.post(url, data={"decision": "needs_revision", "comment": "寫錯的建議（測試資料）", "taken_at": taken_at})
    assert "data-withdraw-revision" in teacher.get(f"/teacher/students/{ids['stu']}").get_data(as_text=True)
    assert client_for(app, "other").post(url + "/withdraw").status_code == 403      # 別班導師不能收回
    page = teacher.post(url + "/withdraw", follow_redirects=True).get_data(as_text=True)
    assert "已收回修改建議" in page and "寫錯的建議（測試資料）</textarea>" in page and "data-withdraw-revision" not in page
    with app.app_context():
        assert db.session.get(PackageReview, review_id).status == "pending"
        assert Notification.query.filter(Notification.recipient_id == ids["stu"],
                                         Notification.message.contains("收回了")).count() == 1
    student_page = client_for(app, "stu").get(f"/student/package-reviews/{review_id}/result", follow_redirects=True)
    assert student_page.status_code == 200 and "寫錯的建議" not in student_page.get_data(as_text=True)
    # 收回後學生又重新送審：舊建議不留給新的內容
    review_id, taken_at = _pending_review(app, ids)
    with app.app_context():
        assert db.session.get(PackageReview, review_id).comment is None
    url = f"/teacher/package-reviews/{review_id}"
    teacher.post(url, data={"decision": "needs_revision", "comment": "改好的建議（測試資料）", "taken_at": taken_at})
    with app.app_context():
        review = db.session.get(PackageReview, review_id)
        assert (review.status, review.comment) == ("needs_revision", "改好的建議（測試資料）")


# ---------- T-12：太長的建議、提醒、空白回覆都留在原頁 ----------

def test_too_long_review_comment_stays_on_page_with_text(bio):
    app, ids = bio
    review_id, taken_at = _pending_review(app, ids)
    long_text = "很長的建議" + "字" * 1000
    response = client_for(app, "teacher").post(
        f"/teacher/package-reviews/{review_id}",
        data={"decision": "needs_revision", "comment": long_text, "taken_at": taken_at})
    page = response.get_data(as_text=True)
    assert response.status_code == 400
    assert "建議沒有送出" in page and "最多 1000 個字" in page
    assert long_text in page                      # 打的字放回欄位
    assert 'data-tsd-decision' in page            # 還是學生頁，不是錯誤頁
    with app.app_context():
        assert db.session.get(PackageReview, review_id).status == "pending"


def test_too_long_reminder_stays_on_page_with_text(bio):
    app, ids = bio
    long_text = "很長的提醒" + "字" * 180
    response = client_for(app, "teacher").post(
        f"/teacher/students/{ids['stu']}/targets/{ids['im']}/remind", data={"message": long_text})
    page = response.get_data(as_text=True)
    assert response.status_code == 400
    assert "提醒沒有送出" in page and long_text in page and "data-target-remind" in page
    with app.app_context():
        assert Notification.query.filter_by(recipient_id=ids["stu"]).count() == 0


def test_blank_reply_goes_back_to_paragraph_with_notice(bio):
    app, ids = bio
    teacher = client_for(app, "teacher")
    teacher.post(f"/teacher/students/{ids['stu']}/autobiography/{ids['output']}/comments",
                 data={"paragraph": 0, "text": "這段請補例子（測試資料）"})
    with app.app_context():
        comment_id = AutobiographyComment.query.one().id
    response = teacher.post(f"/teacher/autobiography-comments/{comment_id}/reply", data={"text": "  "})
    assert response.status_code == 302 and "#paragraph-0" in response.location
    assert "回覆沒有送出" in teacher.get(response.location, follow_redirects=True).get_data(as_text=True)
    with app.app_context():
        assert AutobiographyComment.query.count() == 1


# ---------- T-14：不存在的班級，三處都退回全部負責班級 ----------

def test_unknown_class_falls_back_to_all_classes(bio):
    app, ids = bio
    teacher = client_for(app, "teacher")
    excel = teacher.get("/teacher/class-overview.xlsx?class_name=沒有這個班")
    assert excel.status_code == 200 and "spreadsheetml" in excel.mimetype
    summary = teacher.post("/teacher/class-summary", data={"class_name": "沒有這個班"})
    assert summary.status_code == 200
    assert "已改成您帶的全部學生的摘要" in summary.get_data(as_text=True)


# ---------- T-15：導師端的句子用導師口吻 ----------

def test_rank_error_for_teacher_does_not_say_ask_teacher(results):
    app, ids = results
    data = dict(results_tests.NEW, new_result="waitlist", new_rank="-5", enrolled="")
    teacher_page = results_tests.login(app, "t1").post(
        f"/teacher/students/{ids['s1']}/admission-results", data=data).get_data(as_text=True)
    assert "備取名次請填 1 到 99 的數字。" in teacher_page and "找導師幫你填" not in teacher_page
    student_page = results_tests.login(app, "s1").post("/student/admission-results", data=data).get_data(as_text=True)
    assert "找導師幫你填" in student_page            # 學生端維持原句


def test_semester_warning_on_teacher_page_speaks_to_teacher():
    from pathlib import Path
    html = (Path(__file__).resolve().parent.parent / "app" / "templates" / "teacher_student.html").read_text(encoding="utf-8")
    assert 'term.message|replace("請先上傳並確認成績單", "請提醒學生上傳並確認成績單")' in html


# ---------- T-16：直接送 500 字校名，後端只留 80 字 ----------

def test_school_name_is_cut_to_80_chars_on_server(results):
    app, ids = results
    data = dict(results_tests.NEW, new_school="測" * 500)
    assert results_tests.login(app, "t1").post(
        f"/teacher/students/{ids['s1']}/admission-results", data=data).status_code == 302
    with app.app_context():
        assert len(StudentAdmissionResult.query.one().school_name) == 80


# ---------- T-21：兩種「缺」的算法在畫面上講清楚 ----------

def test_roster_explains_two_ways_of_counting_gaps(bio):
    app, ids = bio
    page = client_for(app, "teacher").get("/teacher/roster").get_data(as_text=True)
    assert 'id="data-gaps"' in page
    assert "data-gap-two-counts" in page and "只算已確認的資料" in page


def test_target_statistics_label_old_year_departments():
    from types import SimpleNamespace as NS
    from app.routes.main import _target_statistics
    new = NS(id=1, school_name="測試科大", department_name="資訊管理系（臺北校區）")
    old = NS(id=2, school_name="測試科大", department_name="資訊管理系（臺北）")
    rows = [{"student": NS(id=7), "targets": [new, old],
             "target_progress": [{"program": new, "old": False}, {"program": old, "old": True}]}]
    school = _target_statistics(rows)[0]
    assert school["count"] == 1
    assert {d["name"] for d in school["departments"]} == {"資訊管理系（臺北校區）", "資訊管理系（臺北）・舊學年度"}


def test_results_page_says_old_year_targets_are_not_listed(bio, monkeypatch):
    from app.services import target_preferences
    app, ids = bio
    monkeypatch.setattr(target_preferences, "published_programs", lambda: [])   # 目標全部變成舊學年度
    page = client_for(app, "teacher").get(f"/teacher/students/{ids['stu']}/admission-results").get_data(as_text=True)
    assert "志願序裡還沒有學校" in page and "舊學年度的目標校系，不列在這裡" in page


# ---------- T-23：送出註解、回覆、標記已處理後有一句確認 ----------

def test_comment_actions_show_confirmation(bio):
    app, ids = bio
    teacher = client_for(app, "teacher")
    sent = teacher.post(f"/teacher/students/{ids['stu']}/autobiography/{ids['output']}/comments",
                        data={"paragraph": 0, "text": "這段請補例子（測試資料）"}, follow_redirects=True)
    assert "註解已送出，學生會收到通知。" in sent.get_data(as_text=True)
    with app.app_context():
        comment_id = AutobiographyComment.query.one().id
    for action, data, words in (("reply", {"text": "再補一句（測試資料）"}, "回覆已送出"),
                                ("resolve", {}, "已標記為處理完成"), ("reopen", {}, "已改回待處理")):
        page = teacher.post(f"/teacher/autobiography-comments/{comment_id}/{action}", data=data,
                            follow_redirects=True).get_data(as_text=True)
        assert words in page, action


# ---------- T-18：效能提示收在側欄寬度內 ----------

def test_perf_toast_stays_inside_sidebar_width():
    from pathlib import Path
    css = (Path(__file__).resolve().parent.parent / "app" / "static" / "css" / "perf-lite.css").read_text(encoding="utf-8")
    assert "body:has(#staff-sidebar) .perf-toast" in css and "max-width: calc(var(--sb-w) - 1rem)" in css


def test_constant_text_is_shared():
    assert "不在你帶的班級" in teacher_scope.NOT_YOUR_STUDENT


def test_kept_reminder_text_is_shown_unfolded():
    """提醒太長被退回時，放回的字不能藏在收合的區塊裡。"""
    from pathlib import Path
    page = (Path(__file__).resolve().parents[1] / "app" / "templates" / "teacher_student.html").read_text(encoding="utf-8")
    assert 'data-target-remind{% if (g.get("teacher_form_keep")' in page
