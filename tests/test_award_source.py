"""獎懲來源標示：導師、科辦看得到每筆獎懲怎麼進來、有沒有改過字、有沒有附佐證。僅為測試資料。"""
from app.extensions import db
from app.models import (DocumentExtraction, Portfolio, PortfolioEvidence, SchoolAwardRecord, SourceDocument, User)
from app.services import award_source
from tests.test_award_certificates import _apply, cert_app, client_for


def add(app, provider, reason="1141學期測試競賽佳作", *, saved=None, title=None, manual=False, evidence=0,
        record_type="reward"):
    """模擬一筆匯入：reason 是匯入時讀到的字，saved 是核對後存的，title 是後來的標題。"""
    with app.app_context():
        student = User.query.filter_by(username="stu").one()
        key = f"{provider}-{reason}-{record_type}"
        document = SourceDocument(owner_id=student.id, document_type="award_record", display_name="獎懲.txt",
                                  file_path="x", sha256="0" * 64, status="confirmed")
        db.session.add(document)
        db.session.flush()
        if provider:
            db.session.add(DocumentExtraction(source_document_id=document.id, provider=provider, status="extracted",
                                              result_json={"rows": [] if manual else [{"key": key, "reason": reason}]}))
        portfolio = None
        if record_type == "reward":
            portfolio = Portfolio(student_id=student.id, title=title or saved or reason, category="competition",
                                  school_year=4, semester=1, source="award_record", source_document_id=document.id,
                                  status="confirmed")
            db.session.add(portfolio)
            db.session.flush()
            for index in range(evidence):
                db.session.add(PortfolioEvidence(portfolio_id=portfolio.id, evidence_type="photo", display_name=f"{index}.png",
                                                 file_path=f"{index}.png"))
        record = SchoolAwardRecord(student_id=student.id, source_document_id=document.id, record_key=key,
                                   portfolio_id=portfolio.id if portfolio else None, record_type=record_type,
                                   reason=saved or reason)
        db.session.add(record)
        db.session.commit()
        return portfolio.id if portfolio else record.id


def texts(app, portfolio_id):
    with app.app_context():
        info = award_source.for_portfolios([db.session.get(Portfolio, portfolio_id)])[portfolio_id]
        return [tag["text"] for tag in info["tags"]], info["original"]


def test_source_label_follows_how_it_was_imported(tmp_path):
    app = cert_app(tmp_path)
    assert texts(app, add(app, "paste")) == (["學生貼上", "沒附佐證"], "")
    assert texts(app, add(app, "rapidocr", evidence=2)) == (["學生上傳檔案", "附 2 份佐證"], "")
    assert texts(app, add(app, "manual", manual=True))[0] == ["學生手動填寫", "沒附佐證"]
    assert texts(app, add(app, None))[0] == ["沒有留下原始資料", "沒附佐證"]


def test_changed_text_and_added_rows_are_marked(tmp_path):
    app = cert_app(tmp_path)
    tags, original = texts(app, add(app, "paste", saved="1141學期測試競賽特優"))
    assert "改過文字" in tags and original == "1141學期測試競賽佳作"
    # 匯入後才在「活動與經歷」改標題，也要看得出來
    assert "改過文字" in texts(app, add(app, "rapidocr", title="全國第一名"))[0]
    # 貼上之後自己多加的列，不能標成「學生貼上」
    assert texts(app, add(app, "paste", "自己加的", manual=True))[0] == ["學生手動填寫", "沒附佐證"]


def test_long_reason_cut_at_150_is_not_treated_as_changed(tmp_path):
    app = cert_app(tmp_path)
    assert "改過文字" not in texts(app, add(app, "paste", "長" * 200, saved="長" * 150))[0]


def test_deleted_evidence_is_not_counted(tmp_path):
    from datetime import datetime
    app = cert_app(tmp_path)
    portfolio_id = add(app, "paste", evidence=1)
    with app.app_context():
        PortfolioEvidence.query.one().deleted_at = datetime(2026, 12, 17)
        db.session.commit()
    assert "沒附佐證" in texts(app, portfolio_id)[0]


def test_teacher_sees_source_but_self_written_records_have_none(tmp_path):
    app = cert_app(tmp_path)
    add(app, "paste", saved="1141學期測試競賽特優")
    with app.app_context():
        student_id = User.query.filter_by(username="stu").one().id
    page = client_for(app, "t1").get(f"/teacher/students/{student_id}").get_data(as_text=True)
    assert 'data-award-source-of="paste"' in page and "匯入時讀到：1141學期測試競賽佳作" in page
    assert "系統不能證明內容是真的" in page
    assert page.count("data-award-source-of=") == 2   # 貼上的、舊資料各一筆；「資訊週志工」是自己寫的，不標
    assert client_for(app, "t2").get(f"/teacher/students/{student_id}").status_code == 403


def test_chief_and_assistant_see_source_for_rewards_and_punishments(tmp_path):
    app = cert_app(tmp_path)
    add(app, "rapidocr")
    add(app, "paste", "測試懲處", record_type="punishment")
    with app.app_context():
        student_id = User.query.filter_by(username="stu").one().id
    for username in ("staff", "assistant"):
        page = client_for(app, username).get(f"/staff/students/{student_id}").get_data(as_text=True)
        assert 'data-award-source-of="rapidocr"' in page and 'data-award-source-of="paste"' in page


def test_certificate_review_reminds_staff_to_check_school_system(tmp_path):
    app = cert_app(tmp_path)
    _apply(app)
    page = client_for(app, "staff").get("/staff/certificates/1").get_data(as_text=True)
    assert "data-award-source-of=" in page and "核准前請對照學校系統" in page
