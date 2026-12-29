"""辨識結果存檔前遮蔽身分證字號與出生日期（2026-12-02）。全部是假資料，僅為測試資料。"""
from app import create_app
from app.extensions import db
from app.models import DocumentExtraction, SourceDocument, User
from app.services.pii_mask import MASK, mask_result, mask_text


def test_mask_text_hides_ids_and_birth_dates_only():
    text = "姓名 測試學生 身分證字號 A123456789 出生日期：民國 93 年 5 月 6 日\n發證日期 113年05月06日 電腦軟體應用 乙級"
    masked = mask_text(text)
    assert "A123456789" not in masked and MASK in masked
    assert "93 年 5 月 6 日" not in masked
    assert "發證日期 113年05月06日" in masked and "電腦軟體應用 乙級" in masked   # 其他日期與證照名稱不動
    assert mask_text("居留證 AC12345678 生日 2005/01/02") == f"居留證 {MASK} 生日 {MASK}"
    assert mask_text("學號 111534105 程式設計 3 92") == "學號 111534105 程式設計 3 92"      # 學號、成績不是身分證格式


def test_mask_result_walks_nested_evidence():
    result = {"raw_text": "B223456789", "ocr_evidence": [{"text": "生日：90.1.2"}], "courses": [{"name": "資料庫"}]}
    masked = mask_result(result)
    assert masked["raw_text"] == MASK and masked["ocr_evidence"][0]["text"] == f"生日：{MASK}"
    assert masked["courses"] == [{"name": "資料庫"}] and result["raw_text"] == "B223456789"   # 不改原物件


def test_extraction_is_masked_when_saved(tmp_path):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "UPLOAD_FOLDER": str(tmp_path)})
    with app.app_context():
        db.create_all()
        user = User(username="fake-pii", display_name="假學生", role="student")
        user.set_password("fake-pw")
        db.session.add(user)
        db.session.flush()
        document = SourceDocument(owner_id=user.id, document_type="credential", display_name="假證照.png",
                                  file_path="fake/path.png", sha256="0" * 64, status="extracted")
        db.session.add(document)
        db.session.flush()
        extraction = DocumentExtraction(source_document_id=document.id, provider="fake", status="extracted",
                                        result_json={"raw_text": "C123456789 出生日期 94年3月4日", "credentials": []})
        db.session.add(extraction)
        db.session.commit()
        assert "C123456789" not in str(db.session.get(DocumentExtraction, extraction.id).result_json)
        extraction.result_json = {**extraction.result_json, "raw_text": "D123456789"}   # 之後重新辨識再存也一樣遮
        db.session.commit()
        db.session.expire_all()
        assert db.session.get(DocumentExtraction, extraction.id).result_json["raw_text"] == MASK
