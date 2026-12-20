"""一鍵更新簡章截圖、備審提醒與報名限制（2026-12-17 使用者）。簡章用程式當場畫的假 PDF，不上網、不用 AI。僅為測試資料。"""
import json

import pytest

from app import create_app
from app.content import portfolio_tips
from app.extensions import db
from app.models import AdmissionProgram, AdmissionRequirementItem, User
from app.services import agent_dispatch, prospectus_pages, prospectus_scoring

URL = "https://www.example.edu.tw/117.pdf"


@pytest.fixture()
def app(tmp_path):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "WTF_CSRF_ENABLED": False,
                      "UPKEEP_FOLDER": str(tmp_path / "upkeep")})
    with app.app_context():
        db.create_all()
        yield app


def _program(code, department, items, status="published", url=URL, year=117, category="管理類四"):
    program = AdmissionProgram(program_code=code, admission_year=year, school_name="測試科技大學", department_name=department,
                               admission_category=category, status=status, data_origin="manual", source_url=url)
    program.items = [AdmissionRequirementItem(source_item_name=name, weight_percent=weight) for name, weight in items]
    db.session.add(program)
    db.session.commit()
    return program


def _brochure():
    import pymupdf
    doc = pymupdf.open()
    doc.new_page().insert_text((60, 80), "招生簡章封面", fontname="china-t")
    page = doc.new_page()
    page.draw_rect(pymupdf.Rect(50, 60, 540, 420))
    for row, text in enumerate(("校系(組)、學程資料", "測試科技大學", "資訊管理系 指定項目 占總成績", "志願代碼 208001", "招生名額 7",
                                "歷年成績 40%", "自傳 60%")):
        page.insert_text((60, 90 + row * 40), text, fontname="china-t", fontsize=14)
    return doc.tobytes()


def test_screenshot_page_and_quota_come_from_the_brochure(app):
    good = _program("208001", "資訊管理系", [("歷年成績", 40), ("自傳", 60)])
    wrong = _program("208002", "海洋考古系", [("潛水測驗", 35), ("口試", 65)], status="candidate")
    fetch = lambda url: (_brochure(), "application/pdf")  # noqa: E731
    result = prospectus_pages.refresh(117, fetch=fetch)
    assert result["images"] == 1 and result["unsure"] == ["測試科技大學海洋考古系"]

    source = prospectus_scoring.official_scoring(good)
    assert source["page"] == 2 and source["quota"] == 7 and source["link"] == f"{URL}#page=2"
    assert prospectus_pages.image_path(source["image"]).read_bytes()[8:12] == b"WEBP"
    assert not prospectus_scoring.official_scoring(wrong).get("image")     # 對不準的不給學生看

    assert prospectus_pages.refresh(117, fetch=fetch)["images"] == 0     # 做過的不重做


def test_checked_data_shipped_with_the_system_is_never_replaced(app):
    program = _program("208003", "資訊管理系（臺北）", [("專業成果", 100)], year=115)
    before = prospectus_scoring.official_scoring(program)
    result = prospectus_pages.refresh(115, fetch=lambda url: pytest.fail("不應該再下載"))
    assert result["kept"] == 1 and prospectus_scoring.official_scoring(program) == before


def test_one_broken_brochure_does_not_stop_the_others(app):
    _program("208009", "打不開的系", [("自傳", 100)], url="https://www.example.edu.tw/broken.pdf")
    _program("208001", "資訊管理系", [("歷年成績", 40), ("自傳", 60)])
    def fetch(url):
        if "broken" in url:
            raise OSError("連不上")
        return _brochure(), "application/pdf"
    result = prospectus_pages.refresh(117, fetch=fetch)
    assert result["images"] == 1 and len(result["failed"]) == 1 and "連不上" in prospectus_pages.summary(result)


def test_new_year_tips_are_used_and_counted(app, tmp_path):
    key = portfolio_tips.key_of("測試科技大學", "資訊管理系", "管理類四")
    entry = {"source": "117 學年度科技校院二年制技優保送及甄審入學招生簡章（聯招會）", "source_url": URL, "checked": "2027-12-01",
             "channel": "技優甄審", "page": "第2頁", "pdf_page": 2, "summary": "只看書面", "tips": [{"text": "要交：自傳。", "page": "第2頁"}]}
    prospectus_pages.folder().mkdir(parents=True)
    (prospectus_pages.folder() / "tips_117.json").write_text(json.dumps({key: entry}, ensure_ascii=False), encoding="utf-8")
    assert portfolio_tips.tips_for(_program("208001", "資訊管理系", [("自傳", 100)]))["year"] == 117
    assert portfolio_tips.years()[-1] == 117 and 117 not in portfolio_tips.bundled_years()


def test_image_needs_login_and_safe_name(app):
    image = prospectus_pages.folder() / "img" / "208001_117.webp"
    image.parent.mkdir(parents=True)
    image.write_bytes(b"RIFF0000WEBP")
    student = User(username="t-student", display_name="測試", role="student")
    student.set_password("test-only-Pass1")
    db.session.add(student)
    db.session.commit()
    client = app.test_client()
    assert client.get("/prospectus-image/208001_117.webp").status_code == 401
    with client.session_transaction() as session:
        session["user_id"] = student.id
    assert client.get("/prospectus-image/208001_117.webp").status_code == 200
    assert client.get("/prospectus-image/..%5Cscoring_117.json").status_code == 404
    assert client.get("/prospectus-image/missing.webp").status_code == 404


def test_one_click_includes_screenshots_without_ai():
    assert agent_dispatch.YEAR_KEYS[-1] == "prospectus-pages-agent"         # 先有校系，才知道截哪一頁
    assert agent_dispatch.AGENTS["prospectus-pages-agent"]["ai"] is False


def test_115_tips_list_documents_and_weights_for_every_program():
    tips = portfolio_tips._skill_tips()[115]
    assert len(tips) == 83
    for key, entry in tips.items():
        texts = [tip["text"] for tip in entry["tips"]]
        assert any(text.startswith("要交：") for text in texts) and any(text.startswith("配分：") for text in texts), key
