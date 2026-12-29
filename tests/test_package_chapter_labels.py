"""12-14 匯出比對：同一位學生匯出北商資管、臺中科大資管（116 技優甄審），逐項對簡章找到的 6 項。"""
from pathlib import Path
from types import SimpleNamespace

from app import create_app
from app.extensions import db
from app.models import AdmissionProgram
from app.services.admission_required_forms import note_page_label, page_label, _with_printed
from app.services.admission_service import import_seed_programs
from app.services.gap_service import chapter_order

CONTENT = Path(__file__).resolve().parent.parent / "app" / "content"
URL_116 = "https://www.jctv.ntut.edu.tw/downloads/116/enter/116enter_general.pdf"


def chapters(code, year=116):
    program = AdmissionProgram.query.filter_by(program_code=code, admission_year=year).one()
    return {chapter["code"]: chapter for chapter in chapter_order(program)}


def with_seed(check):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True})
    with app.app_context():
        db.create_all()
        import_seed_programs()
        import_seed_programs(CONTENT / "admission_demo_national_116.csv")
        check()


def test_ntub_other_ten_percent_covers_other_documents_and_no_study_plan():
    def check():
        ntub = chapters("208003")
        # 簡章：其他（10%）：競賽獎狀或競賽成果、其他有利審查文件
        assert (ntub["07"]["weight"], ntub["10"]["weight"], ntub["10"]["weight_item"]) == (10, 10, "其他")
        # 簡章的繳交資料列了履歷自傳、沒有讀書計畫：讀書計畫不算配分
        assert ntub["04"]["weight"] == 30 and ntub["05"]["weight"] == 0 and not ntub["05"]["listed"]
    with_seed(check)


def test_nutc_competition_and_club_belong_to_other_twenty_percent_and_project_is_listed():
    def check():
        nutc = chapters("208001")
        # 簡章：其他有助於審查之資料（如競賽成果、社團參與等）20%
        assert [nutc[code]["weight"] for code in ("07", "09", "10")] == [20, 20, 20]
        assert nutc["07"]["weight_item"] == "其他有助於審查之資料"
        # 專題作品是繳交資料第 2 項，沒有單獨配分：12-17 樣品定案放在「個人特質與專業技能」底下，不能當成選放
        assert nutc["08"]["weight_item"] == "個人特質與專業技能" and nutc["08"]["listed"]
        assert nutc["05"]["weight"] == 50   # 繳交資料寫「簡歷自傳讀書計畫」
    with_seed(check)


def test_text_keys_do_not_override_confirmed_mapping():
    def check():
        # 115 北商：競賽人工對在「其他 10%」，不能被別的項目說明裡出現的字搶走
        assert chapters("208003", 115)["07"]["weight_item"] == "其他"
    with_seed(check)


def test_page_labels_show_printed_and_pdf_page():
    program = SimpleNamespace(source_url=URL_116)
    assert note_page_label(program, "第64頁") == "第 64 頁（PDF 檔第 72 頁）"
    assert page_label(_with_printed(program, {"page": 77})) == "第 69 頁（PDF 檔第 77 頁）"
    other = SimpleNamespace(source_url="https://example.invalid/x.pdf")   # 沒核對過頁差的簡章照原樣
    assert note_page_label(other, "第64頁") == "第64頁" and page_label(_with_printed(other, {"page": 77})) == "PDF 檔第 77 頁"
