"""12-02 夜間第二輪防呆（R2_guard2.md 的 N1～N7）。全部是假資料，僅為測試資料。"""
import pytest

from app.services import form_library_service as forms


@pytest.mark.parametrize("url", ["http://169.254.169.254/latest/meta-data/", "http://127.0.0.1:5000/admin",
                                 "http://localhost/", "http://10.0.0.5/", "http://[::1]/"])
def test_form_links_never_point_inside(url):
    with pytest.raises(forms.LinkRejected):
        forms.clean_url(url)
    called = []
    status, note = forms.check_link(url, fetch=lambda u, t: called.append(u) or 200)
    assert status == "broken" and "內部網路" in note and not called


def test_announcement_reminder_is_not_sent_twice(tmp_path):
    """N6：導師連按兩次「提醒這些學生」，學生只收到一次。"""
    from tests.test_announcements import _app, _client, _published
    from app.models import Notification
    app = _app(tmp_path)
    announcement_id = _published(app)
    client = _client(app, "t1")
    with app.app_context():
        before = Notification.query.count()
    client.post(f"/announcements/{announcement_id}/remind")
    with app.app_context():
        once = Notification.query.count()
    second = client.post(f"/announcements/{announcement_id}/remind")
    # 12-28 F-22：訊息不再放網址，改看跳回公告頁後畫面上的提示
    assert second.status_code == 302 and "message=" not in second.headers["Location"]
    assert "role=\"status\"" in client.get(second.headers["Location"]).get_data(as_text=True)
    with app.app_context():
        assert once > before and Notification.query.count() == once


