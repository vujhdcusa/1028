"""簡章招生名額（12-02 晚使用者決定）：名額從 app/content/prospectus_quota.json 讀，出處用同一張簡章截圖。
畫面測試一律用 tmp_path 寫假對照檔（僅為測試資料）。"""
import json
from pathlib import Path

from app.services import prospectus_scoring
from tests.test_autobiography import app, login  # noqa: F401
from tests.test_prospectus_scoring import _gap_page, _write_map, seed_program  # noqa: F401

CONTENT = Path(__file__).resolve().parents[1] / "app" / "content"


def _write_quota(tmp_path, monkeypatch, program, entry):
    path = tmp_path / "prospectus_quota.json"
    path.write_text(json.dumps({f"{program.program_code}|{program.admission_year}": entry}), encoding="utf-8")
    monkeypatch.setattr(prospectus_scoring, "QUOTA_FILE", path)


def test_every_116_skill_review_program_has_quota_on_the_screenshot_page():
    scoring = json.loads((CONTENT / "prospectus_scoring.json").read_text(encoding="utf-8-sig"))
    quota = json.loads((CONTENT / "prospectus_quota.json").read_text(encoding="utf-8-sig"))
    keys = [key for key in scoring if key.endswith("|116") and key.split("|")[0].isdigit()]
    assert len(keys) == 77
    for key in keys:
        entry = quota[key]
        assert isinstance(entry["quota"], int) and entry["quota"] > 0, key
        assert entry["page"] == scoring[key]["page"], key  # 名額和配分表在簡章同一頁，截圖才對得上
    older = {key for key in quota if key.endswith("|115")}      # 2026-12-17 全站統一用 115，補上那一年的名額
    assert len(older) == 83
    assert set(quota) - set(keys) - older == {"_source"}
    assert quota["_source"]["pdf_url"].startswith("https://www.jctv.ntut.edu.tw/")
    assert quota["201001|116"]["quota"] == 4  # 簡章第 54 頁：國立虎尾科技大學電機工程系


def test_quota_service_returns_none_for_bad_data(tmp_path, monkeypatch):
    program = type("P", (), {"program_code": "999999", "admission_year": 116})
    monkeypatch.setattr(prospectus_scoring, "QUOTA_FILE", tmp_path / "missing.json")
    assert prospectus_scoring.official_quota(program) is None
    assert prospectus_scoring.official_quota(None) is None
    broken = tmp_path / "broken.json"
    broken.write_text("{不是 JSON", encoding="utf-8")
    monkeypatch.setattr(prospectus_scoring, "QUOTA_FILE", broken)
    assert prospectus_scoring.official_quota(program) is None
    for bad in ({"quota": 0}, {"quota": "4"}, {"quota": True}, {"quota": -1}, "4", {}):
        _write_quota(tmp_path, monkeypatch, program, bad)
        assert prospectus_scoring.official_quota(program) is None, bad
    _write_quota(tmp_path, monkeypatch, program, {"quota": 4, "page": 62})
    assert prospectus_scoring.official_quota(program) == 4


def test_official_block_shows_quota_only_when_there_is_data(app, tmp_path, monkeypatch, seed_program):
    _write_map(tmp_path, monkeypatch, seed_program)
    monkeypatch.setattr(prospectus_scoring, "QUOTA_FILE", tmp_path / "missing.json")
    client = login(app)
    assert "簡章招生名額" not in _gap_page(app, client)
    _write_quota(tmp_path, monkeypatch, seed_program, {"quota": 12, "page": 64})
    block = _gap_page(app, client)
    assert 'data-official-quota="12"' in block and "簡章招生名額：<b>12</b> 名" in block
    assert "下面的簡章截圖" in block
