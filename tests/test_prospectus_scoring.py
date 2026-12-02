"""簡章官方配分區塊與準備度從 0% 開始（12-02 使用者決定）。
配分從資料庫讀；出處（頁碼、截圖）從 app/content/prospectus_scoring.json 讀，測試一律用 tmp_path 寫假對照檔（僅為測試資料）。"""
import json

import pytest

from app.extensions import db
from app.models import AdmissionProgram, Portfolio, StudentTarget, User
from app.services import prospectus_scoring
from app.services.gap_service import analyze_gap
from tests.test_admission_services import make_program, make_student
from tests.test_autobiography import app, login  # noqa: F401


def test_readiness_zero_to_hundred(app):
    with app.app_context():
        student = make_student("zero_full")
        program = make_program([("競賽成果", 70, "competition"), ("社團活動", 30, "activity")])
        gap = analyze_gap(student, program)
        assert gap["readiness"] == 0  # 沒有資料是 0%
        assert sum(item["max_points"] for item in gap["items"]) == 100 == program.total_weight
        for n in range(2):  # 2 筆以上算滿（本系統的標準）
            db.session.add(Portfolio(student_id=student.id, title=f"僅為測試資料{n}", category="competition", status="confirmed"))
            db.session.add(Portfolio(student_id=student.id, title=f"僅為測試資料社團{n}", category="activity", status="confirmed"))
        db.session.flush()
        gap = analyze_gap(student, program)
        assert [item["fraction"] for item in gap["items"]] == [1, 1]
        assert gap["readiness"] == 100  # 全部備齊是 100%


def _write_map(tmp_path, monkeypatch, program, **extra):
    entry = {"school": "測試大學", "department": "測試系", "pdf_url": "https://example.edu/prospectus.pdf",
             "page": 64, "printed_page": "第62頁", "image": "img/prospectus/test.webp",
             "confidence": "high", "weights_match": True, "note": ""}
    entry.update(extra)
    path = tmp_path / "prospectus_scoring.json"
    path.write_text(json.dumps({f"{program.program_code}|{program.admission_year}": entry}, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(prospectus_scoring, "SCORING_FILE", path)


def _gap_page(app, client):
    with app.app_context():
        student = User.query.filter_by(username="stu").one()
        program = AdmissionProgram.query.filter_by(program_code="208003").one()
        if not StudentTarget.query.filter_by(student_id=student.id, rule_version_id=program.id).first():
            db.session.add(StudentTarget(student_id=student.id, rule_version_id=program.id))
            db.session.commit()
        pid = program.id
    html = client.get(f"/student/targets/{pid}").get_data(as_text=True)
    return html.split("data-official-scoring", 1)[1].split("<!-- /official-scoring -->", 1)[0] if "data-official-scoring" in html else ""


@pytest.fixture
def seed_program(app):
    with app.app_context():
        program = AdmissionProgram.query.filter_by(program_code="208003").one()
        return type("P", (), {"program_code": program.program_code, "admission_year": program.admission_year,
                              "total": program.total_weight, "count": len(program.items)})


def test_official_block_table_link_and_screenshot(app, tmp_path, monkeypatch, seed_program):
    _write_map(tmp_path, monkeypatch, seed_program)
    block = _gap_page(app, login(app))
    assert "簡章官方配分" in block
    assert block.count("<tr>") == seed_program.count + 2  # 表頭＋每個評分項目＋合計
    assert f"<td>{seed_program.total}%</td>" in block and "合計" in block
    assert 'href="https://example.edu/prospectus.pdf#page=64"' in block and 'rel="noopener"' in block and 'target="_blank"' in block
    assert "第 64 頁" in block and "第62頁" in block
    assert 'alt="測試大學測試系 簡章配分表截圖"' in block and 'loading="lazy"' in block
    assert "截圖整理中" not in block and "有出入" not in block
    assert "準備度依這張表的配分計算，不是錄取機率" in block


def test_official_block_without_mapping(app, tmp_path, monkeypatch):
    monkeypatch.setattr(prospectus_scoring, "SCORING_FILE", tmp_path / "missing.json")
    block = _gap_page(app, login(app))
    assert "簡章官方配分" in block and "截圖整理中，請先看簡章原文" in block
    assert "<img" not in block and "#page=" not in block


def test_official_block_weights_mismatch_and_no_page(app, tmp_path, monkeypatch, seed_program):
    _write_map(tmp_path, monkeypatch, seed_program, weights_match=False, page=None, image="")
    block = _gap_page(app, login(app))
    assert "系統整理的配分和簡章有出入，以簡章為準" in block
    assert 'href="https://example.edu/prospectus.pdf"' in block and "#page=" not in block  # 沒有頁碼只連到簡章
    assert "截圖整理中" in block


def test_service_handles_bad_file(tmp_path, monkeypatch):
    bad = tmp_path / "bad.json"
    bad.write_text("{壞掉", encoding="utf-8")
    monkeypatch.setattr(prospectus_scoring, "SCORING_FILE", bad)
    program = type("P", (), {"program_code": "1", "admission_year": 115})
    assert prospectus_scoring.official_scoring(program) == {}
    assert prospectus_scoring.official_scoring(None) == {}


def test_technical_bonus_link_only_when_key_exists(app, tmp_path, monkeypatch, seed_program):
    # 12-02 使用者補充：技優甄審證照、競賽優待加分只給連結，說明頁 /student/technical-bonus 由另一個分支做
    _write_map(tmp_path, monkeypatch, seed_program)
    block = _gap_page(app, login(app))
    assert "data-technical-bonus" not in block and "/student/technical-bonus" not in block  # 沒有這個鍵就不顯示

    path = prospectus_scoring.SCORING_FILE
    data = json.loads(path.read_text(encoding="utf-8"))
    data["_technical_bonus|116"] = {"school": "國立臺北科技大學", "department": "技優保送及甄審 優待加分標準",
                                    "pdf_url": "https://example.edu/116.pdf", "page": 11,
                                    "image": "img/prospectus/technical_bonus_116.webp", "note": "僅為測試資料"}
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    with app.app_context():
        program = AdmissionProgram.query.filter_by(program_code="208003").one()
        keys = {key for item in program.items for key in item.category_keys}
        expected = bool(keys & {"credential", "competition"}) or "技優" in f"{program.admission_category}{program.source_note}"
        before = analyze_gap(User.query.filter_by(username="stu").one(), program)["readiness"]
    block = _gap_page(app, login(app))
    assert expected  # 種子校系有證照或競賽項目
    assert 'data-technical-bonus' in block and 'href="/student/technical-bonus"' in block
    assert "第 11～12 頁" in block and "看優待加分說明 →" in block
    with app.app_context():  # 優待加分不改準備度的算法
        program = AdmissionProgram.query.filter_by(program_code="208003").one()
        assert analyze_gap(User.query.filter_by(username="stu").one(), program)["readiness"] == before


def test_technical_bonus_hidden_for_unrelated_program(app, tmp_path, monkeypatch):
    path = tmp_path / "map.json"
    path.write_text(json.dumps({"_technical_bonus|116": {"page": 11}}), encoding="utf-8")
    monkeypatch.setattr(prospectus_scoring, "SCORING_FILE", path)
    with app.app_context():
        program = make_program([("自傳", 100, "autobiography")])
        program.admission_category = "日間部申請入學"
        program.program_code = "DAY-TEST-01"   # 技優甄審的志願代碼是 6 位數字；日間部申請入學不是（僅為測試資料）
        assert prospectus_scoring.technical_bonus(program) == {}
        program.items[0].mapped_categories = "credential"
        # 12-02 最終走查（N2）：優待加分只適用技優甄審；日間部申請入學就算評分項目有證照也不顯示
        assert prospectus_scoring.technical_bonus(program) == {}
        program.admission_category = "二技技優甄審 管理類四"
        assert prospectus_scoring.technical_bonus(program)["page"] == 11


def test_outdated_prospectus_says_not_announced_and_links_announcement_page(app, tmp_path, monkeypatch, seed_program):
    # 12-02 使用者錄影回報：中國科大連到 115 簡章「怎麼只貼舊的？」。不是 116 的簡章要寫清楚查證結果；
    # 簡章放雲端硬碟的，來源連學校公告頁，另寫 PDF 第幾頁（僅為測試資料）
    _write_map(tmp_path, monkeypatch, seed_program, year_status="not_announced", checked_at="2026-12-02",
               latest_note="116 學年度簡章尚未公告（測試），目前顯示 115 學年度簡章供參考，不是今年的。",
               link_url="https://example.edu/announcement")
    block = _gap_page(app, login(app))
    assert 'data-year-status="not_announced"' in block
    assert "116 學年度簡章尚未公告" in block and "查證日期 2026-12-02" in block
    assert 'href="https://example.edu/announcement"' in block and "#page=" not in block
    assert "學年度簡章公告頁" in block and "PDF 第 64 頁" in block


def test_latest_prospectus_has_no_warning(app, tmp_path, monkeypatch, seed_program):
    _write_map(tmp_path, monkeypatch, seed_program, year_status="latest", checked_at="2026-12-02",
               latest_note="已核對為 116 學年度簡章。")
    block = _gap_page(app, login(app))
    assert 'data-year-status="latest"' in block and "official-scoring__year" not in block
    assert 'href="https://example.edu/prospectus.pdf#page=64"' in block
