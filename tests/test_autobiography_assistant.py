"""自傳小助手「幫我改」功能測試（A4 規格）。

驗證項目：
1. 送 AI 前遮蔽個資（姓名、學號換成代號，回傳後換回）。
2. 以建議修改（AutobiographySuggestion，pending 狀態）呈現，不直接覆蓋原文。
3. 防造假檢查：比對新句子與原文，禁止新增原文沒有的數字（如「5 個」改「8 個」會被拒絕）。
4. 路由整合測試：學生與導師端點正常運作。
"""

import pytest
from app.extensions import db
from app.models import AdmissionProgram, AutobiographySuggestion, ClassAdvisor, LearningProfileOutput, StudentProfile, StudentTarget, User
from app.services import autobiography_assistant_service, autobiography_service
from tests.test_autobiography import app  # noqa: F401


def _setup_student_with_draft(app):
    with app.app_context():
        student = User(username="stu_a4", display_name="王小明", role="student", is_active=True)
        student.set_password("pw")
        db.session.add(student)
        db.session.flush()

        profile = StudentProfile(user_id=student.id, student_no="11012345", class_name="資管五甲")
        db.session.add(profile)

        teacher = User(username="tea_a4", display_name="陳導師", role="teacher", is_active=True)
        teacher.set_password("pw")
        db.session.add(teacher)
        db.session.flush()

        db.session.add(ClassAdvisor(teacher_id=teacher.id, class_name="資管五甲", school_year=115))

        prog = AdmissionProgram(
            school_name="雲林科技大學",
            department_name="資訊管理系",
            admission_year=115,
            program_code="DAY-YUNTECH-A4",
            status="published",
        )
        db.session.add(prog)
        db.session.flush()

        output = LearningProfileOutput(
            student_id=student.id,
            output_type=autobiography_service.OUTPUT_TYPE,
            source_snapshot_json={},
            content_json={
                "program_id": prog.id,
                "version": 1,
                "paragraphs": [
                    {
                        "title": "求學歷程",
                        "text": "我是王小明，學號 11012345，我在專科期間完成了 3 個資訊系統專案，獲益良多。"
                    },
                    {
                        "title": "未來展望",
                        "text": "我希望未來能在二技期間持續精進人工智慧與資料庫技術。"
                    }
                ]
            }
        )
        db.session.add(output)
        db.session.commit()
        return student.id, teacher.id, prog.id, output.id


def test_redact_and_unredact_personal_info(app):
    """驗證送 AI 前遮蔽個資（姓名換為 [學生姓名]，學號換為 [學號]），回傳後可正確換回。"""
    sid, _, _, _ = _setup_student_with_draft(app)
    with app.app_context():
        student = db.session.get(User, sid)
        raw_text = "我是王小明，學號 11012345，請多多指教。"

        # 1. 遮蔽個資
        redacted = autobiography_assistant_service.redact_personal_info(raw_text, student)
        assert "王小明" not in redacted
        assert "11012345" not in redacted
        assert "[學生姓名]" in redacted
        assert "[學號]" in redacted or "[號碼]" in redacted

        # 2. 還原個資
        fake_ai_output = "這段文字由 [學生姓名]（學號：[學號]）撰寫，語氣流暢。"
        unredacted = autobiography_assistant_service.unredact_personal_info(fake_ai_output, student)
        assert "[學生姓名]" not in unredacted
        assert "[學號]" not in unredacted
        assert "王小明" in unredacted
        assert "11012345" in unredacted


def test_anti_fabrication_detects_new_numbers():
    """驗證防造假檢查：比對新句子與原文，禁止新增原文沒有的數字。"""
    # 原文無 8，新句新增 8 -> 應拒絕
    orig = "在求學期間我參與了 3 個實務專案。"
    fraud_rep = "在求學期間我主導了 8 個實務專案。"
    with pytest.raises(autobiography_assistant_service.FabricationError) as exc_info:
        autobiography_assistant_service.check_fabrication(orig, fraud_rep)
    assert "8" in str(exc_info.value)

    # 原文為中文數字「三個」，新句改為「八個」或「8 個」-> 應拒絕
    orig_cn = "在求學期間我參與了三個實務專案。"
    fraud_cn = "在求學期間我參與了八個實務專案。"
    with pytest.raises(autobiography_assistant_service.FabricationError):
        autobiography_assistant_service.check_fabrication(orig_cn, fraud_cn)

    # 包含原文已有的數字，或未新增數字 -> 通過檢查
    valid_rep = "在專科修業期間，我參與了 3 個實務系統的開發與建置。"
    autobiography_assistant_service.check_fabrication(orig, valid_rep)

    pure_text_orig = "我熱愛撰寫程式並參與社團活動。"
    pure_text_rep = "我熱愛軟體開發，並積極投入各類社團運作。"
    autobiography_assistant_service.check_fabrication(pure_text_orig, pure_text_rep)


def test_assistant_rewrite_creates_suggestion_without_overwriting(app):
    """驗證小助手改寫以建議修改（pending 狀態）呈現，不直接覆蓋原文。"""
    sid, _, _, oid = _setup_student_with_draft(app)
    with app.app_context():
        student = db.session.get(User, sid)
        output = db.session.get(LearningProfileOutput, oid)
        orig_para_text = output.content_json["paragraphs"][0]["text"]
        start = orig_para_text.index("我在專科期間")
        end = len(orig_para_text)

        # 模擬 AI 提出的精修建議（保留原數字 3，不新增數字）
        mock_replacement = "在專科修業期間，我主導並完成了 3 項資訊系統專案，累積了豐富的實務經驗。"

        suggestion = autobiography_assistant_service.rewrite_selection(
            actor=student,
            student=student,
            output=output,
            paragraph=0,
            start=start,
            end=end,
            replacement_override=mock_replacement
        )

        assert suggestion is not None
        assert suggestion.status == "pending"
        assert suggestion.author_id == student.id
        assert suggestion.original == orig_para_text[start:end]
        assert suggestion.replacement == mock_replacement

        # 確認原文完全未被修改覆蓋
        reloaded_output = db.session.get(LearningProfileOutput, output.id)
        assert reloaded_output.content_json["paragraphs"][0]["text"] == orig_para_text

        # 學生接受後才生成新版本並覆蓋
        from app.services import autobiography_suggestion_service
        new_output = autobiography_suggestion_service.accept(student, suggestion.id)
        assert new_output.id != output.id
        assert mock_replacement in new_output.content_json["paragraphs"][0]["text"]


def test_student_and_teacher_assistant_endpoints(app):
    """驗證學生與導師端點呼叫小助手幫我改。"""
    sid, tid, pid, oid = _setup_student_with_draft(app)

    client = app.test_client()

    # 1. 學生呼叫自己的自傳改寫
    client.post("/login", data={"username": "stu_a4", "password": "pw"})
    resp = client.post(
        f"/student/autobiography/{oid}/assistant-rewrite",
        data={"paragraph": "1", "start": "0", "end": "10"}
    )
    assert resp.status_code in {200, 302}

    with app.app_context():
        sug = AutobiographySuggestion.query.filter_by(student_id=sid, paragraph=1).first()
        assert sug is not None
        assert sug.status == "pending"

    with app.app_context():
        db.session.add(StudentTarget(student_id=sid, rule_version_id=pid))
        db.session.commit()
    page = client.get(f"/student/autobiography?program_id={pid}")
    warning = "接受前，請確認建議沒有加入你未曾參與的活動、社團，或未曾取得的獎項、證照。"
    assert warning in page.get_data(as_text=True)

    # 2. 導師呼叫學生自傳改寫
    tea_client = app.test_client()
    tea_client.post("/staff/login", data={"username": "tea_a4", "password": "pw"})
    t_resp = tea_client.post(
        f"/teacher/students/{sid}/autobiography/{oid}/assistant-rewrite",
        data={"paragraph": "0", "start": "0", "end": "5"}
    )
    assert t_resp.status_code in {200, 302}
    # 11-27 走查：頁面上的按鈕用 JSON 送出，回傳時少匯入 jsonify 造成 500
    j_resp = tea_client.post(
        f"/teacher/students/{sid}/autobiography/{oid}/assistant-rewrite",
        json={"paragraph": 0, "start": 0, "end": 5}
    )
    assert j_resp.status_code == 200 and j_resp.get_json()["ok"] is True
