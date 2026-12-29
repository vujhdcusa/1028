"""電子獎狀整個功能拿掉之後的保護（2026-12-27 使用者決定）。（僅為測試資料）

拿掉的是：科辦電子獎狀／電子證明書／服務證明、TA 證明、公開驗證頁、管理員的電子獎狀開關與科章上傳。
這裡確認三件事：舊網址回 404（不是 500）、原本有入口的頁面照常打開而且不再提到電子獎狀、
資料庫裡留著的舊資料（獎狀列、舊通知）不會讓頁面出錯或冒出來。
資料表與模型刻意保留，所以測試裡還能建 AwardCertificate。
"""
import re

import pytest

from app.extensions import db
from app.models import AuditLog, AwardCertificate, Notification, Portfolio, User
from app.services import feature_switches
from tests.helpers_staff_app import client_for, staff_app

OLD_NOTICE = "有 1 張電子獎狀申請等待處理。"
OLD_STUDENT_NOTICE = "你申請的電子獎狀已核准，可以下載。"


@pytest.fixture()
def app(tmp_path):
    """主任、科助、學生之外加一位管理員；並留下拿掉前的舊資料：一張待核准獎狀、兩則舊通知。"""
    app = staff_app(tmp_path)
    with app.app_context():
        admin = User(username="adm", display_name="合成管理員", role="admin")
        admin.set_password("pw")
        db.session.add(admin)
        record = next(p for p in Portfolio.query.all() if "麗山" in p.title)
        db.session.add(AwardCertificate(portfolio=record, status="pending", title="服務證明", issuer="資管科",
                                        body="僅為測試資料"))
        chief = User.query.filter_by(username="staff").one()
        student = User.query.filter_by(username="stu").one()
        db.session.add(Notification(recipient_id=chief.id, message=OLD_NOTICE, link="/staff/certificates"))
        db.session.add(Notification(recipient_id=chief.id, message="表單待核准上架（僅為測試資料）", link="/staff/forms"))
        db.session.add(Notification(recipient_id=student.id, message=OLD_STUDENT_NOTICE, link="/certificates/1"))
        db.session.commit()
    return app


def page(client, path):
    response = client.get(path)
    assert response.status_code == 200, path
    return response.get_data(as_text=True)


@pytest.mark.parametrize("username, path", [
    ("staff", "/staff/certificates"), ("staff", "/staff/certificates/new"), ("staff", "/staff/certificates/batch"),
    ("staff", "/staff/certificates/1"), ("staff", "/staff/certificates/templates"),
    ("assistant", "/staff/certificates"), ("stu", "/certificates/1"), ("staff", "/certificates/1"),
    (None, "/verify"), (None, "/verify?code=ABCD2345"), ("adm", "/admin/e-certificate"),
])
def test_old_certificate_urls_are_gone_not_broken(app, username, path):
    client = client_for(app, username) if username else app.test_client()
    assert client.get(path).status_code == 404


def test_old_certificate_posts_do_not_change_anything(app):
    with app.app_context():
        record_id = next(p.id for p in Portfolio.query.all() if "麗山" in p.title)
    assert client_for(app, "stu").post(f"/student/portfolio/{record_id}/certificate").status_code == 404
    assert client_for(app, "staff").post("/staff/certificates/approve", data={"ids": ["1"]}).status_code == 404
    assert client_for(app, "adm").post("/admin/certificate-seal").status_code == 404
    assert client_for(app, "adm").post("/admin/e-certificate", data={"enabled": "1"}).status_code == 404
    with app.app_context():
        assert AwardCertificate.query.one().status == "pending"  # 舊資料原封不動


def test_no_route_or_blueprint_is_left(app):
    assert "certificate" not in app.blueprints
    rules = [rule.rule for rule in app.url_map.iter_rules()]
    left = [rule for rule in rules if rule.startswith(("/staff/certificates", "/certificates", "/verify"))
            or "e-certificate" in rule or "certificate-seal" in rule or rule.endswith("/certificate")]
    assert left == []


def test_feature_switch_list_has_no_e_certificate(app):
    assert "e_certificate" not in feature_switches.SWITCHES
    assert all(spec["key"] != "show_e_certificate" for spec in feature_switches.SWITCHES.values())
    admin = client_for(app, "adm")
    html = page(admin, "/admin/feature-switches")
    assert "電子獎狀" not in html and "科章" not in html and 'id="switch-e_certificate"' not in html
    assert html.count("data-feature-switch") >= len(feature_switches.SWITCHES)
    # 舊表單送來的 e_certificate、或沒帶 feature：都不認得，不會存任何設定、也不留操作紀錄
    for data in ({"feature": "e_certificate", "enabled": "0"}, {"enabled": "0"}):
        assert admin.post("/admin/feature-switches", data=data).status_code == 400
    with app.app_context():
        assert AuditLog.query.filter_by(action="system.e_certificate_switch").count() == 0
    # 其他開關照常能切
    assert admin.post("/admin/feature-switches", data={"feature": "two_factor", "enabled": "1"}).status_code == 302
    with app.app_context():
        assert feature_switches.is_enabled("two_factor") is True


def test_pages_that_had_entries_still_open_without_mentioning_it(app):
    with app.app_context():
        record_ids = [p.id for p in Portfolio.query.order_by(Portfolio.id)]  # 學校匯入的服務紀錄、自己寫的各一筆
    student = client_for(app, "stu")
    pages = [(student, f"/student/portfolio/{record_id}/edit") for record_id in record_ids]
    pages += [(student, "/student/portfolio"), (student, "/notifications"), (student, "/help")]
    for username in ("staff", "assistant"):
        client = client_for(app, username)
        pages += [(client, path) for path in ("/staff/dashboard", "/help", "/notifications", "/staff/activity",
                                              "/staff/forms")]
    admin = client_for(app, "adm")
    pages += [(admin, "/admin/feature-switches"), (admin, "/admin/dashboard"), (admin, "/notifications")]
    for client, path in pages:
        html = page(client, path)
        for word in ("電子獎狀", "電子證明", "/staff/certificates", "/verify"):
            assert word not in html, (path, word)


def test_student_record_edit_page_has_no_certificate_form(app):
    with app.app_context():
        record_id = next(p.id for p in Portfolio.query.all() if "麗山" in p.title)
    form = page(client_for(app, "stu"), f"/student/portfolio/{record_id}/edit")
    assert 'id="certificate-title"' not in form and f"/student/portfolio/{record_id}/certificate" not in form
    assert "麗山" in form  # 還是同一筆經歷的修改頁


def test_chief_dashboard_has_no_certificate_todo_or_list(app):
    for username in ("staff", "assistant"):
        html = page(client_for(app, username), "/staff/dashboard")
        assert 'id="staff-certificates"' not in html and "data-admission-deadline" not in html
        # 12-28 首頁定案第二版：科助的件數改放第一塊「轉學轉科有新案件嗎？」，沒有「今天」那一行；主任照舊
        main = html.split("<main", 1)[1].split("</main>", 1)[0]
        assert "待核准" not in main  # 資料庫裡那張待核准的舊獎狀不算待辦
        if username == "staff":
            assert "今天沒有要處理的事" in main
        else:
            assert "data-today" not in main and main.count("<strong>0 件</strong>") == 2


def test_staff_help_has_no_certificate_questions_and_every_link_resolves(app):
    from app.content.help import HELP
    for sections in HELP.values():
        for section in sections:
            for item in section["items"]:
                assert not str(item.get("link", "")).startswith("certificate."), item["q"]
                assert "電子獎狀" not in item["q"]
    # 說明頁每一題都直接算連結；指到已拿掉的頁面會整頁 500，所以四種角色都實際開一次
    for username in ("staff", "assistant", "stu", "t1", "adm"):
        assert "data-help-item" in page(client_for(app, username), "/help")


def test_old_certificate_notifications_are_not_listed_or_counted(app):
    chief = client_for(app, "staff")
    html = page(chief, "/notifications")
    assert OLD_NOTICE not in html and "表單待核准上架（僅為測試資料）" in html
    student_html = page(client_for(app, "stu"), "/notifications")
    assert OLD_STUDENT_NOTICE not in student_html and "/certificates/1" not in student_html
    # 未讀數（右上鈴鐺）也不算舊的獎狀通知：主任只剩 1 則、學生 0 則
    from app.routes.graduation import _visible_notifications
    with app.app_context():
        chief_user = User.query.filter_by(username="staff").one()
        student_user = User.query.filter_by(username="stu").one()
        assert [n.message for n in _visible_notifications(chief_user)] == ["表單待核准上架（僅為測試資料）"]
        assert _visible_notifications(student_user).count() == 0
        assert Notification.query.count() == 3  # 舊通知資料保留，只是不顯示


def test_staff_activity_still_splits_chief_and_assistant(app):
    """原本由電子獎狀測試順便保護：主任、副主任看科辦全部人的紀錄，科助只看自己的，導師不能看。"""
    assert "科辦操作紀錄" in page(client_for(app, "staff"), "/staff/activity")
    assert "我的操作紀錄" in page(client_for(app, "assistant"), "/staff/activity")
    assert client_for(app, "t1").get("/staff/activity").status_code in (401, 403)


def test_old_activity_log_about_a_certificate_shows_without_link(app):
    with app.app_context():
        chief = User.query.filter_by(username="staff").one()
        db.session.add(AuditLog(user_id=chief.id, action="certificate.approve", target_type="award_certificate",
                                target_id=1))
        db.session.commit()
    html = page(client_for(app, "staff"), "/staff/activity")
    assert "獎狀 #1" in html and "/staff/certificates" not in html


@pytest.mark.parametrize(("username", "allowed", "restricted"), [
    ("staff", ("/staff/students", "/staff/classes"), ()),
    ("assistant", ("/staff/forms", "/staff/transfer-students", "/staff/students"), ("/staff/classes",)),
])
def test_staff_sidebar_keeps_role_entries(app, username, allowed, restricted):
    """原本由電子獎狀測試順便保護：科辦側欄的入口與權限（11-26 起科助可看全年級學生，班級只有主任能管）。"""
    client = client_for(app, username)
    html = page(client, "/staff/dashboard")
    entries = re.search(r'<aside class="sidebar" id="staff-sidebar".*?</aside>', html, re.S).group()
    for path in allowed:
        assert f'href="{path}"' in entries
        assert client.get(path).status_code == 200
    for path in restricted:
        assert f'href="{path}"' not in entries
        assert client.get(path).status_code == 403


def test_record_with_old_certificate_is_still_protected_in_trash(app):
    """資料表還在，所以有舊獎狀的經歷仍不能永久刪除（app/services/trash_service.py 的保護刻意保留）。"""
    with app.app_context():
        from app.services import trash_service
        record = next(p for p in Portfolio.query.all() if "麗山" in p.title)
        assert record.certificate is not None and record.certificate.status == "pending"
        assert trash_service.kept_reason(record) != ""
        other = next(p for p in Portfolio.query.all() if "麗山" not in p.title)
        assert trash_service.kept_reason(other) == ""


def test_opening_an_old_certificate_notification_goes_back_to_the_list_not_404(app):
    """舊書籤或舊分頁直接打 /notifications/<編號>/open：標已讀後回通知頁，不轉到已拿掉的獎狀頁。"""
    with app.app_context():
        ids = {n.link: n.id for n in Notification.query.filter(Notification.link.like("%certificates%"))}
    for username, link in (("staff", "/staff/certificates"), ("stu", "/certificates/1")):
        response = client_for(app, username).get(f"/notifications/{ids[link]}/open")
        assert response.status_code == 302 and response.headers["Location"].endswith("/notifications")
        assert client_for(app, username).get(response.headers["Location"]).status_code == 200
    with app.app_context():
        assert Notification.query.filter(Notification.link.like("%certificates%"), Notification.read_at.is_(None)).count() == 0


def test_notification_filter_hides_old_links_but_not_new_notices_about_it(app):
    """過濾只針對舊的獎狀通知：指到已拿掉頁面的也藏；系統更新、公告的標題提到電子獎狀仍要通知到；沒有網址的一般通知不受影響。"""
    from app.routes.graduation import _visible_notifications
    with app.app_context():
        student = User.query.filter_by(username="stu").one()
        db.session.add_all([
            Notification(recipient_id=student.id, message="科辦已開立你的證明書，可以查看。（僅為測試資料）", link="/certificates/7"),
            Notification(recipient_id=student.id, message="系統更新：電子獎狀功能已下架（僅為測試資料）", link="/updates#update-1"),
            Notification(recipient_id=student.id, message="校內公告：電子獎狀停止申請（僅為測試資料）", link="/announcements/1"),
            Notification(recipient_id=student.id, message="沒有網址的提醒（僅為測試資料）"),
            Notification(recipient_id=student.id, message="證照待確認（僅為測試資料）", link="/student/certificates-like"),
        ])
        db.session.commit()
        shown = sorted(n.message for n in _visible_notifications(student))
    assert shown == sorted(["系統更新：電子獎狀功能已下架（僅為測試資料）", "校內公告：電子獎狀停止申請（僅為測試資料）",
                            "沒有網址的提醒（僅為測試資料）", "證照待確認（僅為測試資料）"])
    html = page(client_for(app, "stu"), "/notifications")
    assert "系統更新：電子獎狀功能已下架" in html and "/certificates/7" not in html and OLD_STUDENT_NOTICE not in html


def test_other_user_cannot_open_notification_and_links_stay_on_site(app):
    """原本放在電子獎狀測試裡、和獎狀無關的保護：別人的通知開不了；外站網址只回通知頁，站內路徑才照轉。"""
    with app.app_context():
        stu = User.query.filter_by(username="stu").one()
        outside = Notification(recipient_id=stu.id, message="測試外站", link="//evil.example/x")
        backslash = Notification(recipient_id=stu.id, message="測試反斜線", link="/\\evil.example/x")
        inside = Notification(recipient_id=stu.id, message="測試站內", link="/student/portfolio")
        db.session.add_all([outside, backslash, inside])
        db.session.commit()
        outside_id, backslash_id, inside_id = outside.id, backslash.id, inside.id

    assert client_for(app, "other").get(f"/notifications/{inside_id}/open").status_code == 404
    student = client_for(app, "stu")
    assert student.get(f"/notifications/{outside_id}/open").headers["Location"].endswith("/notifications")
    assert student.get(f"/notifications/{backslash_id}/open").headers["Location"].endswith("/notifications")
    assert student.get(f"/notifications/{inside_id}/open").headers["Location"].endswith("/student/portfolio")


def test_old_certificate_image_still_shows_on_awards_and_internship_resume(app, tmp_path):
    """以前核准時存成佐證的證明書圖片（evidence_type=certificate）刻意保留：競賽／獎狀頁與實習履歷收納匣照常列出。"""
    from datetime import date

    from app.models import PortfolioEvidence, StudentProfile
    from app.services.award_gallery import award_gallery
    from app.services.journey_service import academic_year_of
    with app.app_context():
        student = User.query.filter_by(username="stu").one()
        record = next(p for p in Portfolio.query.all() if "麗山" in p.title)
        (tmp_path / "old-certificate.png").write_bytes(b"\x89PNG\r\n\x1a\n")  # 僅為測試資料
        evidence = PortfolioEvidence(portfolio_id=record.id, evidence_type="certificate", display_name="服務證明.png",
                                     file_path="old-certificate.png")
        db.session.add(evidence)
        profile = StudentProfile.query.filter_by(student_no="111534995").one()
        profile.admission_year = academic_year_of(date.today()) - 3  # 專四：實習履歷開放編輯
        db.session.commit()
        evidence_id = evidence.id
        assert [item.id for item, _ in award_gallery(student)["evidence"]] == [evidence_id]  # 服務類經歷也列入
    client = client_for(app, "stu")
    assert "服務證明.png" in page(client, "/student/awards")
    resume = page(client, "/student/internship-resume")
    assert f'data-evidence-import="{evidence_id}"' in resume
