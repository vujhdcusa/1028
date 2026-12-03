"""科辦電子獎狀：學生從獎懲記錄匯入的服務申請 → 科辦編輯內文後核准或退回 → 產出含驗證碼的獎狀。"""
import re

import pytest

from app import create_app
from app.extensions import db
from app.models import AwardCertificate, ClassAdvisor, Notification, Portfolio, StudentProfile, SystemSetting, User
from app.services.e_certificate_switch import KEY


def cert_app(tmp_path, *, awards_enabled=True):
    """awards_enabled：管理員「功能開關」裡的電子獎狀。2026-11-25 起隱藏時連網址都擋，
    所以測獎狀本身的測試預設打開；測隱藏的測試自己傳 False。"""
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "UPLOAD_FOLDER": str(tmp_path)})
    with app.app_context():
        db.create_all()
        # 11-30 起程式預設開啟，所以「關閉」要明確存一筆 0
        db.session.add(SystemSetting(key=KEY, value="1" if awards_enabled else "0"))
        users = {}
        for username, name, role in [("stu", "王小明", "student"), ("other", "林小美", "student"),
                                     ("staff", "林主任", "staff"), ("assistant", "王科助", "staff"),
                                     ("t1", "陳導師", "teacher"), ("t2", "別班導師", "teacher")]:
            # 獎狀核准限主任、副主任（2026-11-13）：staff 是主任，assistant 是科助
            title = {"staff": "主任", "assistant": "科助"}.get(username)
            user = User(username=username, display_name=name, role=role, job_title=title)
            user.set_password("pw")
            db.session.add(user)
            users[username] = user
        db.session.flush()
        db.session.add(StudentProfile(user_id=users["stu"].id, student_no="111534995", class_name="資管科三甲", admission_year=111))
        db.session.add(StudentProfile(user_id=users["other"].id, student_no="111534997", class_name="資管科三乙", admission_year=111))
        db.session.add(ClassAdvisor(teacher_id=users["t1"].id, class_name="資管科三甲", school_year=115))
        db.session.add(Portfolio(student_id=users["stu"].id, title="1141學期協助資管科麗山國中社團活動共1次",
                                 category="service", school_year=114, semester=1, source="award_record"))
        db.session.add(Portfolio(student_id=users["stu"].id, title="資訊週志工", category="service"))
        db.session.commit()
    return app


def client_for(app, username):
    client = app.test_client()
    client.post("/login", data={"username": username, "password": "pw"})
    return client


def _record_id(app, title_part):
    with app.app_context():
        return next(p.id for p in Portfolio.query.all() if title_part in p.title)


def _apply(app):
    record_id = _record_id(app, "麗山")
    response = client_for(app, "stu").post(f"/student/portfolio/{record_id}/certificate")
    with app.app_context():
        return response, AwardCertificate.query.one()


def test_student_applies_and_body_is_prefilled(tmp_path):
    app = cert_app(tmp_path)

    response, cert = _apply(app)

    assert response.status_code == 302
    assert cert.status == "pending"
    # 11-30 學校格式證明書：寫學號＋姓名，不寫班級
    assert "本校五專資訊管理科 111534995 王小明 同學" in cert.body
    assert "114 學年度第 1 學期" in cert.body
    assert "協助資管科麗山國中社團活動共1次" in cert.body
    assert "1141學期" not in cert.body
    assert cert.verify_code is None


def test_only_award_record_service_can_apply(tmp_path):
    app = cert_app(tmp_path)
    record_id = _record_id(app, "資訊週")

    response = client_for(app, "stu").post(f"/student/portfolio/{record_id}/certificate")

    assert response.status_code == 400
    with app.app_context():
        assert AwardCertificate.query.count() == 0


def test_other_student_cannot_apply_for_my_record(tmp_path):
    app = cert_app(tmp_path)
    record_id = _record_id(app, "麗山")

    response = client_for(app, "other").post(f"/student/portfolio/{record_id}/certificate")

    assert response.status_code == 404


def test_applying_twice_keeps_one_request(tmp_path):
    app = cert_app(tmp_path)
    _apply(app)
    record_id = _record_id(app, "麗山")

    client_for(app, "stu").post(f"/student/portfolio/{record_id}/certificate")

    with app.app_context():
        assert AwardCertificate.query.count() == 1


def test_staff_lists_pending_requests(tmp_path):
    app = cert_app(tmp_path)
    _apply(app)

    html = client_for(app, "staff").get("/staff/certificates").get_data(as_text=True)

    assert "王小明" in html and "麗山國中" in html


def test_students_and_teachers_cannot_open_staff_pages(tmp_path):
    app = cert_app(tmp_path)
    _, cert = _apply(app)

    assert client_for(app, "stu").get("/staff/certificates").status_code == 403
    assert client_for(app, "t1").get(f"/staff/certificates/{cert.id}").status_code == 403


def test_staff_edits_body_and_approves(tmp_path):
    app = cert_app(tmp_path)
    _, cert = _apply(app)

    response = client_for(app, "staff").post(f"/staff/certificates/{cert.id}", data={
        "action": "approve", "title": "服務證明", "issuer": "資訊管理科",
        "body": "茲證明 王小明 同學熱心服務，特此證明。",
    })

    assert response.status_code == 302
    with app.app_context():
        cert = db.session.get(AwardCertificate, cert.id)
        assert cert.status == "approved"
        assert cert.body == "茲證明 王小明 同學熱心服務，特此證明。"
        assert cert.verify_code and len(cert.verify_code) == 8
        assert cert.issued_on is not None
        assert cert.reviewed_by.username == "staff"


def test_return_requires_reason_and_student_can_reapply(tmp_path):
    app = cert_app(tmp_path)
    _, cert = _apply(app)
    staff = client_for(app, "staff")

    missing = staff.post(f"/staff/certificates/{cert.id}", data={"action": "return", "return_reason": "", "body": cert.body})
    returned = staff.post(f"/staff/certificates/{cert.id}", data={"action": "return", "return_reason": "查無這筆紀錄", "body": cert.body})

    assert missing.status_code == 400
    assert returned.status_code == 302
    html = client_for(app, "stu").get(f"/student/portfolio/{_record_id(app, '麗山')}/edit").get_data(as_text=True)
    assert "查無這筆紀錄" in html
    _apply(app)
    with app.app_context():
        assert AwardCertificate.query.one().status == "pending"


def _approved(app):
    _, cert = _apply(app)
    client_for(app, "staff").post(f"/staff/certificates/{cert.id}", data={
        "action": "approve", "title": "服務證明", "issuer": "資訊管理科", "body": cert.body})
    with app.app_context():
        return db.session.get(AwardCertificate, cert.id)


def test_certificate_page_visible_to_owner_staff_and_own_class_teacher(tmp_path):
    app = cert_app(tmp_path)
    cert = _approved(app)
    url = f"/certificates/{cert.id}"

    owner_html = client_for(app, "stu").get(url).get_data(as_text=True)
    assert "服務證明" in owner_html and cert.verify_code in owner_html
    assert client_for(app, "staff").get(url).status_code == 200
    assert client_for(app, "t1").get(url).status_code == 200
    assert client_for(app, "t2").get(url).status_code == 403
    assert client_for(app, "other").get(url).status_code == 403


def test_certificate_uses_school_emblem_name_and_pattern_border(tmp_path):
    # 11-16 新版型（校徽、系名、圖樣邊框）；舊版是 11-09 的綠色外框。
    # 11-30 起服務證明、TA 證明改用學校格式證明書（校徽＋全銜），圖樣邊框只留給活動證明等其他種類
    app = cert_app(tmp_path)
    cert = _approved(app)
    client = client_for(app, "stu")
    html = client.get(f"/certificates/{cert.id}").get_data(as_text=True)
    assert 'src="/static/img/ukn-school-emblem.jfif"' in html
    assert "康寧學校財團法人康寧大學" in html and "服務證明書" in html
    assert 'class="pattern pattern--top"' not in html
    assert client.get("/static/img/ukn-school-emblem.jfif").status_code == 200
    assert client.get("/static/img/certificate-border.svg").status_code == 200


def test_pending_certificate_cannot_be_viewed_by_student(tmp_path):
    app = cert_app(tmp_path)
    _, cert = _apply(app)

    assert client_for(app, "stu").get(f"/certificates/{cert.id}").status_code == 404


def test_public_verify_page_masks_name(tmp_path):
    app = cert_app(tmp_path)
    cert = _approved(app)

    found = app.test_client().get(f"/verify?code={cert.verify_code}").get_data(as_text=True)
    missing = app.test_client().get("/verify?code=ZZZZZZZZ").get_data(as_text=True)

    assert "王○明" in found and "王小明" not in found and "111534995" not in found
    assert "資訊管理科" in found
    assert "查無" in missing


def test_approved_certificate_becomes_department_source_record(tmp_path):
    app = cert_app(tmp_path)
    _approved(app)

    html = client_for(app, "stu").get("/student/portfolio").get_data(as_text=True)

    assert "科辦電子獎狀" in html


def test_staff_dashboard_shows_pending_certificate_count(tmp_path):
    app = cert_app(tmp_path, awards_enabled=True)
    cert_id = _pending_cert_id(app)

    for username in ("staff", "assistant"):
        client = client_for(app, username)
        html = client.get("/staff/dashboard").get_data(as_text=True)
        # 12-02 走查第 32 項：只有主任或副主任能核准，科助的待辦不算這件，清單寫「等主任核准」
        assert ("1 件電子獎狀待核准" in html) == (username == "staff")
        if username == "assistant":
            assert "等主任核准的電子獎狀（1）" in html and "今天沒有要處理的事" in html
        assert f'href="/staff/certificates/{cert_id}"' in html
        assert 'id="staff-certificates"' in html
        if username == "assistant":
            assert 'href="/staff/certificates/new"' in html
            assert client.get("/staff/certificates/new").status_code == 200


@pytest.mark.parametrize(("username", "allowed", "restricted"), [
    ("staff", ("/staff/students", "/staff/classes"), ()),
    ("assistant", ("/staff/forms", "/staff/transfer-students", "/staff/students"), ("/staff/classes",)),  # 11-26 起科助可看全年級學生
])
def test_staff_dashboard_hides_disabled_awards_and_keeps_role_entries(tmp_path, username, allowed, restricted):
    app = cert_app(tmp_path, awards_enabled=False)
    cert_id = _pending_cert_id(app)  # 僅為測試資料：模擬關閉前已有待核准紀錄
    client = client_for(app, username)
    response = client.get("/staff/dashboard")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    # 企劃書 A1：關掉獎狀後沒有待辦；12-02 走查第 31 項起「資料待確認」的學生是要留意的人數，不算待辦
    assert "今天沒有要處理的事" in html
    assert "電子獎狀" not in html  # 走查 P1-16（2026-11-25）：隱藏時完全不提電子獎狀，不再寫「功能目前關閉」
    assert 'id="staff-certificates"' not in html
    assert f'href="/staff/certificates/{cert_id}"' not in html
    # 12-02 走查第 31 項：工作台不再重列側欄，入口與權限改看側欄
    entries = re.search(r'<aside class="sidebar" id="staff-sidebar".*?</aside>', html, re.S).group()
    for path in allowed:
        assert f'href="{path}"' in entries
        assert client.get(path).status_code == 200
    for path in restricted:
        assert f'href="{path}"' not in entries
        assert client.get(path).status_code == 403


def test_body_converts_grade_back_to_academic_year(tmp_path):
    app = cert_app(tmp_path)
    with app.app_context():
        record = next(p for p in Portfolio.query.all() if "麗山" in p.title)
        record.school_year = 4  # 111 入學的專四 = 114 學年度
        db.session.commit()

    _, cert = _apply(app)

    assert "114 學年度第 1 學期" in cert.body and "年甲班" not in cert.body


def test_approved_certificate_cannot_be_returned_or_reapproved(tmp_path):
    app = cert_app(tmp_path)
    _, cert = _apply(app)
    staff = client_for(app, 'staff')
    url = f'/staff/certificates/{cert.id}'
    assert staff.post(url, data={'action': 'approve'}).status_code == 302
    with app.app_context():
        code = db.session.get(AwardCertificate, cert.id).verify_code
    assert staff.post(url, data={'action': 'return', 'return_reason': '測試'}).status_code == 409
    assert staff.post(url, data={'action': 'approve'}).status_code == 409
    with app.app_context():
        stored = db.session.get(AwardCertificate, cert.id)
        assert stored.status == 'approved' and stored.verify_code == code
    assert '查無' not in staff.get('/verify', query_string={'code': code}).get_data(as_text=True)
    page = staff.get(url).get_data(as_text=True)
    assert '已處理' in page and 'value="return"' not in page


# ---------- 核准限主任、副主任（2026-11-13） ----------

def _pending_cert_id(app):
    with app.app_context():
        record = Portfolio.query.filter(Portfolio.title.like("%麗山%")).first()
        cert = AwardCertificate(portfolio=record, title="服務證明", body="內文", issuer="資管科", status="pending")
        db.session.add(cert)
        db.session.commit()
        return cert.id


def test_assistant_cannot_approve_but_can_save_edits(tmp_path):
    from app.services.certificate_service import can_approve

    app = cert_app(tmp_path, awards_enabled=True)
    cert_id = _pending_cert_id(app)
    assistant = client_for(app, "assistant")
    page = assistant.get(f"/staff/certificates/{cert_id}").get_data(as_text=True)
    assert "儲存修改，請主任核准" in page and 'value="approve"' not in page

    denied = assistant.post(f"/staff/certificates/{cert_id}", data={"action": "approve", "body": "改過的內文"})
    assert denied.status_code == 403
    saved = assistant.post(f"/staff/certificates/{cert_id}", data={"action": "save", "body": "科助改過的內文"})
    assert saved.status_code == 302
    with app.app_context():
        cert = db.session.get(AwardCertificate, cert_id)
        assert cert.status == "pending" and cert.body == "科助改過的內文" and not cert.verify_code
        assert can_approve(User.query.filter_by(username="staff").one())
        assert not can_approve(User.query.filter_by(username="assistant").one())


def test_assistant_issue_waits_for_director_who_approves_selected(tmp_path):
    app = cert_app(tmp_path, awards_enabled=True)
    response = client_for(app, "assistant").post("/staff/certificates/new", data={
        "student_no": "111534995", "kind": "service", "event": "協助資管科資訊週", "school_year": "114", "semester": "1"})
    assert response.status_code == 302 and response.headers["Location"].endswith("/staff/certificates")
    with app.app_context():
        cert = AwardCertificate.query.filter_by(status="pending").one()
        assert not cert.verify_code
        cert_id = cert.id
        assert Notification.query.filter(Notification.message.like("%電子獎狀%")).count() == 0  # 還沒核准不通知

    director = client_for(app, "staff")
    assert "核准勾選的獎狀" in director.get("/staff/certificates").get_data(as_text=True)
    assert client_for(app, "assistant").post("/staff/certificates/approve", data={"ids": [str(cert_id)]}).status_code == 403
    director.post("/staff/certificates/approve", data={"ids": [str(cert_id)]})
    with app.app_context():
        cert = db.session.get(AwardCertificate, cert_id)
        assert cert.status == "approved" and cert.verify_code and cert.reviewed_by.username == "staff"
        assert Notification.query.filter(Notification.message.like("%電子獎狀%")).count() == 1


def test_staff_activity_director_sees_everyone_assistant_sees_own(tmp_path):
    app = cert_app(tmp_path)
    client_for(app, "assistant").post("/staff/certificates/new", data={
        "student_no": "111534995", "kind": "service", "event": "科助建立的", "school_year": "114", "semester": "1"})
    client_for(app, "staff").post("/staff/certificates/new", data={
        "student_no": "111534995", "kind": "service", "event": "主任開立的", "school_year": "114", "semester": "1"})

    director = client_for(app, "staff").get("/staff/activity").get_data(as_text=True)
    assistant = client_for(app, "assistant").get("/staff/activity").get_data(as_text=True)
    assert "科辦操作紀錄" in director and "王科助" in director and "林主任" in director
    assert "我的操作紀錄" in assistant and assistant.count("科辦開立電子獎狀") == 1 and "林主任" not in assistant
    assert client_for(app, "t1").get("/staff/activity").status_code in (401, 403)


def test_issue_page_preview_fills_body_same_as_real_issue(tmp_path):
    """12-03 使用者：開立頁上面選好之後自動填入內文。帶入的字要和真的開立出來的一樣；缺東西時先不帶。（僅為測試資料）"""
    app = cert_app(tmp_path, awards_enabled=True)
    client = client_for(app, "assistant")
    page = client.get("/staff/certificates/new").get_data(as_text=True)
    assert "data-preview-url=" in page and "data-issue-body" in page
    query = {"student_no": "111534995", "kind": "service", "event": "協助資管科資訊週", "school_year": "114", "semester": "1"}
    preview = client.get("/staff/certificates/new/preview", query_string=query).get_json()
    assert preview["missing"] == [] and "{" not in preview["body"] and "111534995" in preview["body"]
    # 缺學生、缺事由：不帶內文，說缺什麼
    empty = client.get("/staff/certificates/new/preview", query_string={**query, "student_no": "999999999", "event": ""}).get_json()
    assert empty["body"] == "" and "學生學號" in empty["missing"] and "服務事由" in empty["missing"]
    # 不寫學期：句子裡沒有「第 學期」
    no_term = client.get("/staff/certificates/new/preview", query_string={**query, "semester": ""}).get_json()
    assert "學期" not in no_term["body"] and no_term["body"]
    # 和真的開立（內文留空）出來的一模一樣
    client.post("/staff/certificates/new", data=query)
    with app.app_context():
        assert AwardCertificate.query.one().body == preview["body"]
    # 學生不能呼叫
    assert client_for(app, "stu").get("/staff/certificates/new/preview", query_string=query).status_code in (302, 403)
