"""學校格式 TA／服務證明書（2026-11-30）：版面、字號、科章、證明書圖片存成經歷佐證、實習履歷收納匣、功能開關預設開啟。
全部合成資料；科章用程式畫的假章（conftest 的 no_real_seal 已把科章位置指到暫存資料夾）。"""
from datetime import date
from io import BytesIO

from PIL import Image, ImageDraw

from app.extensions import db
from app.models import AuditLog, AwardCertificate, PortfolioEvidence, SystemSetting, User
from app.services import certificate_layout, certificate_service, feature_switches, seal_image
from tests.test_award_certificates import cert_app, client_for


def issue_ta(app, course="電腦軟體應用丙級證照輔導班", semester="1"):
    data = {"student_no": "111534995", "kind": "ta", "event": "", "course": course,
            "school_year": "114", "semester": semester}
    return client_for(app, "staff").post("/staff/certificates/new", data=data)


def fake_seal_photo():
    """白底（帶一點灰）上的藍色橢圓與字樣，模擬拍照的科章。"""
    image = Image.new("RGB", (600, 400), (226, 228, 231))
    draw = ImageDraw.Draw(image)
    draw.ellipse((60, 60, 540, 340), outline=(40, 90, 200), width=14)
    draw.rectangle((220, 170, 380, 230), fill=(40, 90, 200))
    out = BytesIO()
    image.save(out, "JPEG")
    return out.getvalue()


def test_ta_body_uses_school_sentence(tmp_path):
    app = cert_app(tmp_path)
    issue_ta(app)
    with app.app_context():
        cert = AwardCertificate.query.one()
        # 11-30 使用者：學號＋姓名，不寫班級、不寫時數
        assert cert.body == ("本校五專資訊管理科 111534995 王小明 同學於 114 學年度第 1 學期擔任資訊管理科"
                             "「電腦軟體應用丙級證照輔導班」課程 TA，認真負責、表現卓越。")
        assert "年甲班" not in cert.body and "小時" not in cert.body


def test_number_counts_same_day_and_never_changes(tmp_path):
    app = cert_app(tmp_path)
    data = {"student_no": "111534995", "kind": "ta", "course": "網頁設計", "school_year": "114", "semester": "1"}
    client_for(app, "assistant").post("/staff/certificates/new", data=data)  # 科助建立：待核准、id 最小
    issue_ta(app, course="資料庫系統")
    issue_ta(app, course="程式設計")
    with app.app_context():
        late, first, second = AwardCertificate.query.order_by(AwardCertificate.id).all()
        today = date.today()
        prefix = f"{today.year - 1911:03d}{today.month:02d}{today.day:02d}"
        assert late.status == "pending" and certificate_layout.number(late) is None
        assert certificate_layout.number(first) == prefix + "001"
        assert certificate_layout.number(second) == prefix + "002"
        late_id = late.id
    # 之後才核准的（id 比較小）排在後面，前兩張號碼不變
    client_for(app, "staff").post(f"/staff/certificates/{late_id}", data={"action": "approve"})
    with app.app_context():
        late, first, second = AwardCertificate.query.order_by(AwardCertificate.id).all()
        assert certificate_layout.number(first) == prefix + "001"
        assert certificate_layout.number(second) == prefix + "002"
        assert certificate_layout.number(late) == prefix + "003"


def test_certificate_page_shows_school_layout_without_seal(tmp_path):
    app = cert_app(tmp_path)
    issue_ta(app)
    with app.app_context():
        cert = AwardCertificate.query.one()
        code, cert_id = cert.verify_code, cert.id
    page = client_for(app, "stu").get(f"/certificates/{cert_id}").get_data(as_text=True)
    for text in ("康寧學校財團法人康寧大學", "TA 證明書", "康商資字第", "特此證明", "資訊管理科",
                 code, "/verify?code=" + code, "DFKai-SB"):
        assert text in page
    assert "董事長" not in page  # 學校格式不用舊獎狀外框
    assert "/certificates/seal.png" not in page  # 沒有科章就只顯示驗證碼


def test_certificate_page_stamps_seal_when_uploaded(tmp_path):
    app = cert_app(tmp_path)
    with app.app_context():
        seal_image.save(fake_seal_photo())
    issue_ta(app)
    with app.app_context():
        cert_id = AwardCertificate.query.one().id
    client = client_for(app, "stu")
    page = client.get(f"/certificates/{cert_id}").get_data(as_text=True)
    assert "/certificates/seal.png" in page
    seal = client.get("/certificates/seal.png")
    assert seal.status_code == 200 and seal.mimetype == "image/png"
    with Image.open(BytesIO(seal.data)) as image:
        assert image.mode == "RGBA"
        assert image.getpixel((0, 0))[3] == 0  # 背景透明
        assert image.width < 600  # 裁掉空白


def test_activity_certificate_keeps_award_frame(tmp_path):
    app = cert_app(tmp_path)
    with app.app_context():
        cert = AwardCertificate.query.first()
        assert cert is None
        from app.models import Portfolio
        record = Portfolio.query.filter_by(title="資訊週志工").one()
        cert = AwardCertificate(portfolio=record, kind="activity", title="活動證明", body="茲證明…", issuer="資管科",
                                status="approved", issued_on=date.today(), verify_code="ABCDEFGH")
        db.session.add(cert)
        db.session.commit()
        cert_id = cert.id
    page = client_for(app, "staff").get(f"/certificates/{cert_id}").get_data(as_text=True)
    assert "董事長" in page and "康商資字第" not in page


def test_approval_saves_certificate_png_as_portfolio_evidence(tmp_path):
    app = cert_app(tmp_path)
    issue_ta(app)
    with app.app_context():
        cert = AwardCertificate.query.one()
        evidence = PortfolioEvidence.query.filter_by(portfolio_id=cert.portfolio_id, evidence_type="certificate").one()
        assert evidence.display_name.startswith("TA證明書_") and evidence.display_name.endswith(".png")
        from app.services import storage_service
        with Image.open(storage_service.local_path(evidence.file_path)) as image:
            assert image.size == (1654, 2339)
        # 再核准一次不會重複產生
        certificate_layout.save_as_evidence(cert)
        assert PortfolioEvidence.query.filter_by(evidence_type="certificate").count() == 1
        # 獎狀頁、實習履歷收納匣都帶得到
        from app.services.award_gallery import award_gallery
        from app.services.internship_resume import importable_evidence
        student = User.query.filter_by(username="stu").one()
        assert [item.id for item, _ in award_gallery(student)["evidence"]] == [evidence.id]
        images = importable_evidence(student)
        assert images[0]["id"] == evidence.id and images[0]["kind"] == "證明書"


def test_pending_certificate_gets_no_image_until_approved(tmp_path):
    app = cert_app(tmp_path)
    data = {"student_no": "111534995", "kind": "ta", "course": "資料庫系統", "school_year": "114", "semester": "1"}
    client_for(app, "assistant").post("/staff/certificates/new", data=data)
    with app.app_context():
        cert = AwardCertificate.query.one()
        assert cert.status == "pending"
        assert PortfolioEvidence.query.filter_by(evidence_type="certificate").count() == 0
        assert certificate_layout.fields(cert)["number"] == "字號（核准後產生）"
        cert_id = cert.id
    client_for(app, "staff").post(f"/staff/certificates/{cert_id}", data={"action": "approve"})
    with app.app_context():
        assert PortfolioEvidence.query.filter_by(evidence_type="certificate").count() == 1


def test_only_admin_can_upload_seal_and_it_is_logged(tmp_path):
    app = cert_app(tmp_path)
    with app.app_context():
        admin = User(username="adm", display_name="管理員", role="admin")
        admin.set_password("pw")
        db.session.add(admin)
        db.session.commit()
    staff = client_for(app, "staff").post("/admin/certificate-seal",
                                          data={"seal": (BytesIO(fake_seal_photo()), "seal.jpg")})
    assert staff.status_code in (302, 403)
    with app.app_context():
        assert not seal_image.has_seal()
    client = client_for(app, "adm")
    page = client.get("/admin/feature-switches").get_data(as_text=True)
    assert "證明書科章" in page and "科長同意" not in page and "尚未上傳科章" in page
    done = client.post("/admin/certificate-seal", data={"seal": (BytesIO(fake_seal_photo()), "seal.jpg")})
    assert done.status_code == 302
    with app.app_context():
        assert seal_image.has_seal()
        assert AuditLog.query.filter_by(action="system.certificate_seal_upload").count() == 1
    bad = client.post("/admin/certificate-seal", data={"seal": (BytesIO(b"not an image"), "x.png")})
    assert bad.status_code == 400 and "讀不到這張圖片" in bad.get_data(as_text=True)


def test_e_certificate_is_on_by_default_but_saved_off_stays_off(tmp_path):
    app = cert_app(tmp_path)
    key = feature_switches.SWITCHES["e_certificate"]["key"]
    with app.app_context():
        SystemSetting.query.filter_by(key=key).delete()  # 從來沒存過＝程式預設
        db.session.commit()
        assert feature_switches.is_enabled("e_certificate") is True
        db.session.add(SystemSetting(key=key, value="0"))
        db.session.commit()
        assert feature_switches.is_enabled("e_certificate") is False


def test_internship_resume_page_lists_certificate_image_for_tray(tmp_path):
    from app.models import StudentProfile
    from app.services.journey_service import academic_year_of
    app = cert_app(tmp_path)
    issue_ta(app)
    with app.app_context():
        profile = StudentProfile.query.filter_by(student_no="111534995").one()
        profile.admission_year = academic_year_of(date.today()) - 3  # 專四：實習履歷開放編輯
        db.session.commit()
        evidence_id = PortfolioEvidence.query.filter_by(evidence_type="certificate").one().id
    client = client_for(app, "stu")
    html = client.get("/student/internship-resume").get_data(as_text=True)
    assert "我的經歷圖片" in html and f'data-evidence-import="{evidence_id}"' in html
    assert 'data-evidence-import-url="/student/autobiography/import-evidence/0"' in html
    tray = client.post(f"/student/autobiography/import-evidence/{evidence_id}")
    assert tray.status_code == 200 and tray.get_json()["id"]


# ---- 多種職務與證明書範本（11-30 使用者補充） ----

def issue(app, kind, user="staff", **form):
    data = {"student_no": "111534995", "kind": kind, "school_year": "114", "semester": "2"}
    data.update(form)
    return client_for(app, user).post("/staff/certificates/new", data=data)


def test_issue_page_lists_job_kinds_and_issues_each(tmp_path):
    app = cert_app(tmp_path)
    page = client_for(app, "staff").get("/staff/certificates/new").get_data(as_text=True)
    for name in ("電腦教室維修", "證照輔導課助理（TA）", "服務", "課程 TA", "其他職務（自填）"):
        assert name in page
    issue(app, "lab_maintenance")
    issue(app, "cert_tutor", course="電腦軟體應用丙級")
    issue(app, "other", event="課輔小老師")
    missing = issue(app, "cert_tutor", course="")
    assert missing.status_code == 400 and "請填寫課名" in missing.get_data(as_text=True)
    with app.app_context():
        lab, tutor, other = AwardCertificate.query.order_by(AwardCertificate.id).all()
        who = "本校五專資訊管理科 111534995 王小明 同學於 114 學年度第 2 學期"
        assert (lab.kind, lab.title) == ("lab_maintenance", "電腦教室維修人員證明")
        assert lab.body == who + "擔任資訊管理科電腦教室維修人員，認真負責、表現卓越。"
        assert tutor.title == "證照輔導課助理證明"
        assert tutor.body == who + "擔任資訊管理科「電腦軟體應用丙級」證照輔導課助理，認真負責、表現卓越。"
        assert (other.title, other.body) == ("課輔小老師證明", who + "擔任資訊管理科課輔小老師，認真負責、表現卓越。")
        for cert in (lab, tutor, other):
            assert "{" not in cert.body and "{" not in cert.title  # 替換欄位都有填
            assert certificate_layout.heading(cert).endswith("證明書")
        assert PortfolioEvidence.query.filter_by(evidence_type="certificate").count() == 3
        lab_id = lab.id
    page = client_for(app, "stu").get(f"/certificates/{lab_id}").get_data(as_text=True)
    assert "電腦教室維修人員證明書" in page and "康商資字第" in page
    listing = client_for(app, "staff").get("/staff/certificates").get_data(as_text=True)
    assert "電腦教室維修人員證明" in listing and "證明書範本" in listing


def admin_client(app):
    with app.app_context():
        if not User.query.filter_by(username="adm").first():
            admin = User(username="adm", display_name="管理員", role="admin")
            admin.set_password("pw")
            db.session.add(admin)
            db.session.commit()
    return client_for(app, "adm")


def test_editing_template_changes_new_certificates_only(tmp_path):
    app = cert_app(tmp_path)
    issue(app, "lab_maintenance")
    with app.app_context():
        old = AwardCertificate.query.one()
        old_body, old_code = old.body, old.verify_code
    assert client_for(app, "assistant").get("/staff/certificate-templates").status_code == 403  # 科助不能改
    saved = client_for(app, "staff").post("/staff/certificate-templates", data={
        "action": "save", "code": "lab_maintenance", "name": "電腦教室維修", "title": "電腦教室維護人員證明",
        "body": "茲證明 {學號} {姓名} 同學於 {學年度} 學年度第 {學期} 學期擔任電腦教室維護人員", "closing": "表現優良。"})
    assert saved.status_code == 302
    issue(app, "lab_maintenance", semester="1")
    with app.app_context():
        old, new = AwardCertificate.query.order_by(AwardCertificate.id).all()
        assert old.body == old_body and old.title == "電腦教室維修人員證明"  # 已核准的不變
        assert new.title == "電腦教室維護人員證明"
        assert new.body == "茲證明 111534995 王小明 同學於 114 學年度第 1 學期擔任電腦教室維護人員，表現優良。"
        assert AuditLog.query.filter_by(action="certificate.template_update").count() == 1
    verify = client_for(app, "stu").get(f"/verify?code={old_code}").get_data(as_text=True)
    assert "電腦教室維修人員證明" in verify
    bad = client_for(app, "staff").post("/staff/certificate-templates", data={
        "action": "save", "code": "lab_maintenance", "name": "x", "title": "x", "body": "{班級}同學", "closing": ""})
    assert bad.status_code == 400 and "不是可用的替換欄位" in bad.get_data(as_text=True)


def test_admin_adds_and_disables_a_new_kind(tmp_path):
    app = cert_app(tmp_path)
    client = admin_client(app)
    created = client.post("/staff/certificate-templates", data={
        "action": "create", "name": "課輔小老師", "title": "課輔小老師證明",
        "body": "本校五專資訊管理科 {學號} {姓名} 同學於 {學年度} 學年度第 {學期} 學期擔任資訊管理科「{課名}」課輔小老師",
        "closing": "認真負責、表現卓越。"})
    assert created.status_code == 302
    page = client_for(app, "staff").get("/staff/certificates/new").get_data(as_text=True)
    assert 'value="c1"' in page and "課輔小老師" in page
    batch_page = client_for(app, "staff").get("/staff/certificates/batch").get_data(as_text=True)
    assert 'value="c1"' in batch_page
    issue(app, "c1", course="程式設計")
    with app.app_context():
        cert = AwardCertificate.query.one()
        assert cert.kind == "c1" and cert.title == "課輔小老師證明" and "「程式設計」課輔小老師" in cert.body
        cert_id = cert.id
    client.post("/staff/certificate-templates", data={"action": "disable", "code": "c1"})
    page = client_for(app, "staff").get("/staff/certificates/new").get_data(as_text=True)
    assert 'value="c1"' not in page
    assert issue(app, "c1", course="程式設計").status_code == 400
    assert "課輔小老師證明書" in client_for(app, "stu").get(f"/certificates/{cert_id}").get_data(as_text=True)
    builtin = client.post("/staff/certificate-templates", data={"action": "disable", "code": "lab_maintenance"})
    assert builtin.status_code == 400
    with app.app_context():
        actions = {log.action for log in AuditLog.query.all()}
        assert {"certificate.template_create", "certificate.template_active"} <= actions


def test_batch_issue_with_job_kind(tmp_path):
    app = cert_app(tmp_path)
    client = client_for(app, "staff")
    rows = "學號,職務或課名,,日期\n111534995,電腦軟體應用丙級,,2025-10-20"
    preview = client.post("/staff/certificates/batch", data={"rows": rows, "kind": "cert_tutor", "action": "preview"})
    assert "確認建立 1 張「證照輔導課助理證明」" in preview.get_data(as_text=True)
    client.post("/staff/certificates/batch", data={"rows": rows, "kind": "cert_tutor", "action": "confirm"})
    with app.app_context():
        cert = AwardCertificate.query.one()
        assert cert.kind == "cert_tutor" and cert.title == "證照輔導課助理證明"
        assert cert.body == ("本校五專資訊管理科 111534995 王小明 同學於 114 學年度第 1 學期擔任資訊管理科"
                             "「電腦軟體應用丙級」證照輔導課助理，認真負責、表現卓越。")
        assert PortfolioEvidence.query.filter_by(evidence_type="certificate").count() == 1


def test_issue_page_wording_follows_who_can_approve(tmp_path):
    """科助送出後是待核准，開立頁不能寫「直接核准」；主任照舊。"""
    app = cert_app(tmp_path)
    assistant = client_for(app, "assistant").get("/staff/certificates/new").get_data(as_text=True)
    assert "直接核准" not in assistant and "開立並核准" not in assistant
    assert "送出後等主任或副主任核准" in assistant and "送出，等主任核准" in assistant
    chief = client_for(app, "staff").get("/staff/certificates/new").get_data(as_text=True)
    assert "送出後直接核准" in chief and "開立並核准" in chief
