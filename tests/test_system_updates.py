"""系統更新公告（2026-12-24 使用者：公告修好哪些功能，讓大家和負責測試的 AI 知道要測什麼）。全部假資料，僅為測試資料。"""
import pytest

from app.extensions import db
from app.models import Announcement, AuditLog, Notification, User
from app.services import announcement_service, feedback
from tests.test_feedback import app, client_for  # noqa: F401

FORM = {"title": "測試更新", "note": "僅為測試資料", "what-0": "檔名太長也能上傳", "how-0": "上傳長檔名的圖片，應該成功",
        "page-0": "/student/files", "ref-0": "F-378", "roles-0": ["student"],
        "what-2": "操作紀錄看得懂", "how-2": "切換開關後看操作紀錄", "roles-2": ["admin"]}


def publish(app, **extra):  # noqa: F811
    return client_for(app, "fake-admin").post("/admin/updates", data={**FORM, **extra})


@pytest.mark.parametrize("name", ["fake-stu", "fake-t", "fake-admin"])
def test_everyone_sees_the_update_and_gets_one_notice(app, name):  # noqa: F811
    assert publish(app).status_code == 302
    client = client_for(app, name)
    page = client.get("/updates").get_data(as_text=True)
    assert "檔名太長也能上傳" in page and "怎麼確認" in page and "不要改程式碼" in page
    assert ("發布更新" in page) == (name == "fake-admin")
    assert "系統更新" in client.get("/feedback").get_data(as_text=True)      # 信封按鈕進去就看得到分頁
    with app.app_context():
        assert Notification.query.filter(Notification.message == "系統更新：測試更新").count() == 3


def test_filter_and_report_one_item(app):  # noqa: F811
    publish(app)
    client = client_for(app, "fake-stu")
    page = client.get("/updates?role=admin").get_data(as_text=True)
    assert "操作紀錄看得懂" in page and "檔名太長也能上傳" not in page and 'value="2"' in page   # 篩選後編號不變
    with app.app_context():
        update_id = Announcement.query.one().id
    form = client.get(f"/feedback?update={update_id}&item=1&from=/student/files").get_data(as_text=True)
    assert "【系統更新「測試更新」第 1 項：檔名太長也能上傳】" in form
    for bad in (f"update={update_id}&item=9", "update=999&item=1", "update=x&item=y"):
        assert "【系統更新" not in client.get(f"/feedback?{bad}").get_data(as_text=True)


def test_only_admin_can_publish_and_bad_input_is_explained(app):  # noqa: F811
    for name in ("fake-stu", "fake-t"):
        assert client_for(app, name).get("/admin/updates").status_code == 403
        assert client_for(app, name).post("/admin/updates", data=FORM).status_code == 403
    assert app.test_client().get("/updates").status_code == 401
    for extra, words in (({"title": " "}, "請填標題"), ({"how-0": ""}, "要同時填"), ({"page-0": "https://x.test"}, "站內網址"),
                         ({"page-0": "//x.test"}, "站內網址"), ({"what-0": "字" * 201}, "太長")):
        response = publish(app, **extra)
        html = response.get_data(as_text=True)
        assert response.status_code == 400 and words in html and "操作紀錄看得懂" in html     # 已填的內容還在
    with app.app_context():
        assert Announcement.query.count() == 0


def test_edit_does_not_notify_again_and_withdraw_keeps_the_record(app):  # noqa: F811
    publish(app)
    admin = client_for(app, "fake-admin")
    with app.app_context():
        update_id = Announcement.query.one().id
        before = Notification.query.count()
    assert 'value="檔名太長也能上傳"' in admin.get(f"/admin/updates/{update_id}").get_data(as_text=True)
    admin.post(f"/admin/updates/{update_id}", data={**FORM, "what-0": "改過的項目"})
    assert "改過的項目" in admin.get("/updates").get_data(as_text=True)
    with app.app_context():
        assert Notification.query.count() == before
    assert admin.post(f"/admin/updates/{update_id}/withdraw").status_code == 302
    assert "改過的項目" not in admin.get("/updates").get_data(as_text=True)
    with app.app_context():
        assert Announcement.query.one().status == "withdrawn"
        assert all(n.link is None for n in Notification.query.filter(Notification.message.contains("系統更新")))
        assert {"system_update.publish", "system_update.edit", "system_update.withdraw"} <= {r.action for r in AuditLog.query.all()}


def test_other_announcement_pages_do_not_list_it(app):  # noqa: F811
    publish(app)
    student = client_for(app, "fake-stu")
    assert "測試更新" not in student.get("/announcements").get_data(as_text=True)
    assert "測試更新" not in client_for(app, "fake-admin").get("/admin/announcements").get_data(as_text=True)
    with app.app_context():
        row = Announcement.query.one()
        update_id = row.id
        assert announcement_service.public_list() == [] and not announcement_service.is_public(row)
    assert student.get(f"/announcements/{update_id}").status_code == 404


def test_notify_only_admins_but_everyone_can_still_read(app):  # noqa: F811
    """F-428：正式上線後每修一點就通知全站太吵，可以選只通知管理員，並記住上次的選擇。"""
    admin = client_for(app, "fake-admin")
    assert 'value="all" checked' in admin.get("/admin/updates").get_data(as_text=True)
    publish(app, notify="admin")
    with app.app_context():
        ids = [n.recipient_id for n in Notification.query.all()]
        assert ids == [User.query.filter_by(username="fake-admin").one().id]
    assert "檔名太長也能上傳" in client_for(app, "fake-stu").get("/updates").get_data(as_text=True)
    assert 'value="admin" checked' in admin.get("/admin/updates").get_data(as_text=True)


def test_text_is_shown_as_plain_text(app):  # noqa: F811
    publish(app, **{"what-0": "<script>alert(1)</script>{{7*7}}"})
    page = client_for(app, "fake-stu").get("/updates").get_data(as_text=True)
    assert "<script>alert(1)</script>" not in page and "{{7*7}}" in page
    assert feedback.CATEGORIES  # 回報頁的類型沒有被動到
