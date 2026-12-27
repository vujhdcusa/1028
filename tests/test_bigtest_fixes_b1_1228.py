"""12-28 大測試第一組修正（F-01、F-04、F-07～F-10、F-12～F-15、F-26）。（僅為測試資料）

只用測試用戶端與記憶體資料庫；姓名、學號都是假的。
"""
import re
from datetime import datetime, timezone
from types import SimpleNamespace

from app.extensions import db
from app.models import (Announcement, AuditLog, ClassAdvisor, FormCategory, FormItem, StudentProfile,
                        SystemSetting, User)
from app.services import assistant_permissions, audit_service, chief_student_view
from tests.helpers_staff_app import client_for, staff_app


def turn_off(app, *keys):
    """主任把科助的幾個開關關掉。"""
    with app.app_context():
        for key in keys:
            db.session.add(SystemSetting(key=assistant_permissions.KEY_PREFIX + key, value="0"))
        db.session.commit()


def main_of(html):
    return html.split("<main", 1)[1].split("</main>", 1)[0]


def test_f01_export_menu_hidden_when_assistant_cannot_export(tmp_path):
    app = staff_app(tmp_path)
    html = client_for(app, "assistant").get("/staff/students").get_data(as_text=True)
    assert "data-export-all" in html  # 開關開著時照舊有匯出
    turn_off(app, "meeting_export")
    assistant = client_for(app, "assistant")
    html = assistant.get("/staff/students").get_data(as_text=True)
    assert "data-export-all" not in html and "data-export-by-class" not in html
    assert assistant.get("/staff/meeting/export.xlsx?scope=all").status_code == 403  # 後端本來就擋
    # 主任不受開關影響
    assert "data-export-all" in client_for(app, "staff").get("/staff/students").get_data(as_text=True)


def test_f01_export_menu_hidden_when_assistant_cannot_view_meeting(tmp_path):
    app = staff_app(tmp_path)
    turn_off(app, "meeting_view")
    html = client_for(app, "assistant").get("/staff/students").get_data(as_text=True)
    assert "data-export-all" not in html


def test_f04_credit_card_says_not_open_when_permission_off(tmp_path):
    app = staff_app(tmp_path)
    main = main_of(client_for(app, "assistant").get("/staff/dashboard").get_data(as_text=True))
    assert "目前沒有等你確認的轉學抵免" in main and "data-credit-readonly" not in main
    turn_off(app, "transfer_credit")
    main = main_of(client_for(app, "assistant").get("/staff/dashboard").get_data(as_text=True))
    assert "data-credit-readonly" in main
    assert "目前沒有等你確認的轉學抵免" not in main and "轉學抵免待確認" not in main
    assert "要確認請找主任" in main or "要看請找主任" in main


def test_f07_view_labels_do_not_name_a_role():
    for action in ("staff.student_view", "staff.student_document_view", "staff.meeting_list",
                   "staff.package_upload_view", "staff.package_upload_download"):
        assert "科主任" not in audit_service.label(action)
    assert audit_service.label("staff.student_view") == "檢視學生詳細資料"
    assert audit_service.label("staff.meeting_list") == "查看達成率與預警名單"


def test_f08_f09_activity_shows_names_group_and_can_hide_view_logs(tmp_path):
    app = staff_app(tmp_path)
    with app.app_context():
        actor = User.query.filter_by(username="assistant").one()
        category = FormCategory(name="請假類（僅為測試資料）")
        db.session.add(category)
        db.session.flush()
        item = FormItem(category_id=category.id, title="請假單（僅為測試資料）", created_by_id=actor.id)
        notice = Announcement(kind="dept", title="期末週公告（僅為測試資料）", body="內容", audience="staff", status="published",
                              created_by=actor.id)
        db.session.add_all([item, notice])
        db.session.flush()
        db.session.add_all([
            AuditLog(user_id=actor.id, action="form.publish", target_type="form_item", target_id=item.id),
            AuditLog(user_id=actor.id, action="announcement.publish", target_type="announcement", target_id=notice.id),
            AuditLog(user_id=actor.id, action="form.update", target_type="form_item", target_id=9999),
            AuditLog(user_id=actor.id, action="staff.meeting_list",
                     detail_json={"metric": "alert", "group_by": "class", "group": "資管科三甲", "count": 1}),
            AuditLog(user_id=actor.id, action="staff.meeting_list",
                     detail_json={"metric": "alert", "group_by": "class", "group": "", "count": 2}),
        ])
        db.session.commit()
    chief = client_for(app, "staff")
    html = chief.get("/staff/activity").get_data(as_text=True)
    table = html.split("data-activity-table", 1)[1].split("</table>", 1)[0]
    assert "表單：請假單（僅為測試資料）" in table
    assert "公告：期末週公告（僅為測試資料）" in table
    assert "form_item #" not in table and "announcement #" not in table
    assert "表單 #9999" in table  # 查不到名稱（例如已不在）也不印程式內部名稱
    assert re.search(r'<td class="mono">資管科三甲</td>', table) and re.search(r'<td class="mono">全部</td>', table)
    assert "選要看的動作" not in html and 'name="kind"' in html
    # 不看查看類紀錄：名單查看的兩筆不見，上架與發布還在
    html = chief.get("/staff/activity?kind=no_view").get_data(as_text=True)
    table = html.split("data-activity-table", 1)[1].split("</table>", 1)[0]
    assert "查看達成率與預警名單" not in table
    assert "表單：請假單（僅為測試資料）" in table and "公告：期末週公告（僅為測試資料）" in table
    assert '<option value="no_view" selected>' in html
    # 亂填的值當成沒選
    assert chief.get("/staff/activity?kind=xyz").status_code == 200


def test_f10_class_assignment_add_and_remove_show_messages(tmp_path):
    app = staff_app(tmp_path)
    chief = client_for(app, "staff")
    with app.app_context():
        teacher_id = User.query.filter_by(username="t2").one().id
    page = chief.post("/staff/classes", data={"teacher_id": teacher_id, "class_name": "資管科三乙"},
                      follow_redirects=True).get_data(as_text=True)
    assert "已指派 別班導師 負責「資管科三乙」。" in page
    with app.app_context():
        advisor_id = ClassAdvisor.query.filter_by(teacher_id=teacher_id, class_name="資管科三乙").one().id
    page = chief.post(f"/staff/classes/{advisor_id}/delete", follow_redirects=True).get_data(as_text=True)
    assert "已移除 別班導師 的「資管科三乙」指派。" in page
    with app.app_context():
        assert db.session.get(ClassAdvisor, advisor_id) is None
    # 再移除一次、或移除不存在的編號：說明已經不在了
    page = chief.post(f"/staff/classes/{advisor_id}/delete", follow_redirects=True).get_data(as_text=True)
    assert "這筆指派已經不在了" in page
    page = chief.post("/staff/classes/999999/delete", follow_redirects=True).get_data(as_text=True)
    assert "這筆指派已經不在了" in page


def test_f12_attention_card_says_how_many_deferred_are_left_out(tmp_path, monkeypatch):
    app = staff_app(tmp_path)
    with app.app_context():
        profile = StudentProfile.query.filter_by(student_no="111534997").one()
        profile.deferred_graduation = True
        db.session.commit()
    monkeypatch.setattr(chief_student_view, "_summary_for_list", lambda student, shared: ("gap", ["專業證照"]))
    main = main_of(client_for(app, "staff").get("/staff/dashboard").get_data(as_text=True))
    card = re.search(r'status=gap"[^>]*data-staff-attention>.*?</a>', main, re.S).group(0)
    assert "<strong>1</strong>" in card  # 人數算法不變：不含延畢生，和點進去的名單一樣
    assert "另有延畢生 1 位沒有算在這裡" in card
    other = re.search(r'status=check"[^>]*data-staff-attention>.*?</a>', main, re.S).group(0)
    assert "延畢生" not in other  # 沒有延畢生落在這一類就不寫


def test_f12_no_deferred_note_without_deferred_students(tmp_path, monkeypatch):
    app = staff_app(tmp_path)
    monkeypatch.setattr(chief_student_view, "_summary_for_list", lambda student, shared: ("gap", ["專業證照"]))
    main = main_of(client_for(app, "staff").get("/staff/dashboard").get_data(as_text=True))
    assert "<strong>2</strong>" in main and "延畢生" not in main.split("home-attention-title", 1)[1].split("</section>", 1)[0]


def _publish(app, kind):
    with app.app_context():
        author = User.query.filter_by(username="staff").one()
        db.session.add(Announcement(kind=kind, title="測試公告（僅為測試資料）", body="內容",
                                    audience="student,teacher,staff", status="published",
                                    created_by=author.id, published_at=datetime.now(timezone.utc)))
        db.session.commit()


def test_f13_home_announcement_label_follows_kind(tmp_path):
    app = staff_app(tmp_path)
    _publish(app, "dept")
    html = client_for(app, "staff").get("/staff/dashboard").get_data(as_text=True)
    line = html.split("data-latest-announcement", 1)[1].split("</p>", 1)[0]
    assert "<b data-announcement-kind>校內公告</b>" in line and "二技公告" not in line
    assert "最新公告" in line


def test_f13_admission_announcement_still_labelled_admission(tmp_path):
    app = staff_app(tmp_path)
    _publish(app, "admission")
    html = client_for(app, "staff").get("/staff/dashboard").get_data(as_text=True)
    line = html.split("data-latest-announcement", 1)[1].split("</p>", 1)[0]
    assert "<b data-announcement-kind>二技公告</b>" in line


def test_f14_heat_table_hint_only_when_many_groups(tmp_path):
    app = staff_app(tmp_path)
    with app.app_context():
        for index in range(9):  # 加到超過 8 個班
            user = User(username=f"more{index}", display_name=f"測試生{index}（僅為測試資料）", role="student")
            user.set_password("pw")
            db.session.add(user)
            db.session.flush()
            db.session.add(StudentProfile(user_id=user.id, student_no=f"11153480{index}",
                                          class_name=f"測試班{index}", admission_year=111))
        db.session.commit()
    chief = client_for(app, "staff")
    by_class = chief.get("/staff/meeting?group_by=class").get_data(as_text=True)
    assert "data-heat-swipe" in by_class and "可以左右滑動看右邊的組別" in by_class
    by_grade = chief.get("/staff/meeting?group_by=grade").get_data(as_text=True)
    assert "data-heat-swipe" not in by_grade


def test_f15_students_table_has_swipe_hint(tmp_path):
    app = staff_app(tmp_path)
    html = client_for(app, "staff").get("/staff/students").get_data(as_text=True)
    assert "data-swipe-hint" in html and "可以左右滑動看自傳狀態、不及格、懲處等欄位" in html
    assert html.index("data-swipe-hint") < html.index('class="data-table list-table"')
    # 查不到人時沒有表格，也不放提示
    empty = client_for(app, "staff").get("/staff/students?q=查無此人").get_data(as_text=True)
    assert "data-swipe-hint" not in empty


def test_f26_bio_status_without_draft_is_not_started(monkeypatch):
    target = SimpleNamespace(program=object())
    monkeypatch.setattr(chief_student_view, "latest_review", lambda student, program: SimpleNamespace(status="pending"))
    monkeypatch.setattr(chief_student_view.autobiography_service, "latest_draft", lambda student, program: None)
    assert chief_student_view.bio_status(object(), [target]) == ("未開始", "tag--warn")
    monkeypatch.setattr(chief_student_view, "latest_review",
                        lambda student, program: SimpleNamespace(status="needs_revision"))
    assert chief_student_view.bio_status(object(), [target])[0] == "未開始"
    # 有自傳草稿時照審查狀態顯示（原本的行為）
    monkeypatch.setattr(chief_student_view.autobiography_service, "latest_draft", lambda student, program: object())
    assert chief_student_view.bio_status(object(), [target])[0] == "請修改"
    monkeypatch.setattr(chief_student_view, "latest_review", lambda student, program: SimpleNamespace(status="pending"))
    assert chief_student_view.bio_status(object(), [target])[0] == "待審閱"
    monkeypatch.setattr(chief_student_view, "latest_review", lambda student, program: None)
    assert chief_student_view.bio_status(object(), [target])[0] == "草稿中"
