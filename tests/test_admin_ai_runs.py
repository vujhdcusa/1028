"""管理員「AI 執行紀錄」頁與管理員頁背景方塊。僅為測試資料（合成）。"""
import re
from datetime import datetime, timezone
from pathlib import Path

import pytest

from app import create_app
from app.extensions import db
from app.models import AgentTask, AuditLog, DocumentExtraction, SourceDocument, StudentProfile, User

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture()
def app(tmp_path):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "WTF_CSRF_ENABLED": False,
                      "TWO_FACTOR_REQUIRED": False, "ADMIN_TWO_FACTOR_REQUIRED": False,
                      "UPLOAD_FOLDER": str(tmp_path)})
    with app.app_context():
        db.create_all()
        for username, role, name in (("adm", "admin", "合成管理員"), ("tea", "teacher", "合成老師"),
                                      ("113534901", "student", "王小測")):
            user = User(username=username, display_name=name, role=role)
            user.set_password("pw")
            db.session.add(user)
        db.session.flush()
        stu = User.query.filter_by(username="113534901").one()
        db.session.add(StudentProfile(user_id=stu.id, student_no="113534901", class_name="資管科三甲", admission_year=113))
        db.session.commit()
    return app


def login(app, username):
    client = app.test_client()
    client.post("/login", data={"username": username, "password": "pw"})
    return client


def seed(app):
    with app.app_context():
        stu = User.query.filter_by(username="113534901").one()
        adm = User.query.filter_by(username="adm").one()
        # 成績單辨識：2 成功（1 已確認）、1 失敗
        for i, (status, confirmed) in enumerate((("extracted", True), ("extracted", False), ("failed", False))):
            doc = SourceDocument(owner_id=stu.id, document_type="transcript", display_name=f"王小測成績單{i}.pdf",
                                 file_path=f"x{i}", sha256=str(i) * 64,
                                 status="extracted" if status == "extracted" else "analysis_failed")
            db.session.add(doc)
            db.session.flush()
            db.session.add(DocumentExtraction(source_document_id=doc.id, provider="rapidocr", status=status,
                                              error_message="辨識失敗" if status == "failed" else None,
                                              confirmed_at=datetime.now(timezone.utc) if confirmed else None,
                                              confirmed_by_id=stu.id if confirmed else None))
        # 自傳輔助：2 次生成、1 次手寫（轉人工）
        for _ in range(2):
            db.session.add(AuditLog(user_id=stu.id, action="autobiography.generate", target_type="learning_profile_output",
                                    target_id=1, detail_json={"program_id": 1, "provider": "gemini"}))
        db.session.add(AuditLog(user_id=stu.id, action="autobiography.manual", target_type="learning_profile_output", target_id=2))
        # 二技簡章擷取：1 成功、1 失敗
        db.session.add(AgentTask(task_type="admission_extract", requester_id=adm.id, status="succeeded",
                                 result_json={"created": ["A1", "A2"], "provider": "gemini"}))
        db.session.add(AgentTask(task_type="admission_extract", requester_id=adm.id, status="failed", error_message="找不到檔案"))
        db.session.commit()


def test_only_admin_sees_ai_runs(app):
    assert login(app, "tea").get("/admin/ai-runs").status_code in (302, 403)
    assert login(app, "adm").get("/admin/ai-runs").status_code == 200


def test_ai_runs_empty_state_is_friendly(app):
    html = login(app, "adm").get("/admin/ai-runs").get_data(as_text=True)
    assert "還沒有" in html


def test_ai_runs_counts_each_feature(app):
    seed(app)
    html = login(app, "adm").get("/admin/ai-runs").get_data(as_text=True)

    def section(key):
        return re.search(rf'data-ai-run="{key}".*?</section>', html, re.S).group(0)

    transcript, auto, brochure = section("transcript"), section("autobiography"), section("brochure")
    assert 'data-total="3"' in transcript and 'data-failed="1"' in transcript and 'data-confirmed="1"' in transcript
    assert 'data-total="2"' in auto and 'data-manual="1"' in auto
    assert 'data-total="2"' in brochure and 'data-failed="1"' in brochure


def test_ai_runs_never_shows_names_or_student_numbers(app):
    seed(app)
    html = login(app, "adm").get("/admin/ai-runs").get_data(as_text=True)
    assert "王小測" not in html and "113534901" not in html


def test_ai_runs_linked_from_ai_settings(app):
    assert "/admin/ai-runs" in login(app, "adm").get("/admin/ai").get_data(as_text=True)


def test_admin_pages_make_background_squares_visible():
    """11-24 回報管理員頁看不到方塊：濃度被壓到約 10%，又被不透明卡片蓋住。"""
    css = (ROOT / "app/static/css/bg-squares.css").read_text(encoding="utf-8")
    rule = re.search(r'html\[data-staff-ui="admin"\] \.bg-squares:not\(\.bg-squares--panel\) \{(.*?)\}', css, re.S)
    assert rule, "管理員頁需要自己的方塊濃度規則"
    assert "opacity: 1" in rule.group(1)
    strength = float(re.search(r"--sq-strength:\s*([\d.]+)", rule.group(1)).group(1))
    assert strength >= .3
    assert re.search(r'html\[data-staff-ui="admin"\] \.work-panel[^{]*\{[^}]*color-mix', css, re.S)
