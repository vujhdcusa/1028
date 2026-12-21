"""簡章配分頁對照檔（app/content/prospectus_scoring.json）格式與截圖檢查（2026-12-02）。

資料由 scripts/build_prospectus_scoring.py 產生；畫面依這個格式讀，欄位不能少。
"""

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "app" / "content" / "prospectus_scoring.json"
STATIC = ROOT / "app" / "static"
FIELDS = {"school", "department", "pdf_url", "page", "printed_page", "image", "confidence", "weights_match", "note"}
# 12-02：學年度查證（scripts/prospectus_year_status.py 寫入）；link_url 只有簡章放雲端硬碟或附件網址會變的才有
YEAR_FIELDS = {"year_status", "checked_at", "latest_note"}
# must_know（12-21）：容易漏掉的規定，人工對照簡章截圖才寫，畫面直接顯示
OPTIONAL_FIELDS = {"link_url", "must_know"}
YEAR_STATUSES = {"latest", "current", "not_announced", "not_offered", "superseded"}


def _load():
    return json.loads(DATA.read_text(encoding="utf-8"))


def _seed_programs():
    spec = importlib.util.spec_from_file_location("build_prospectus_scoring",
                                                  ROOT / "scripts" / "build_prospectus_scoring.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.load_programs()


def test_every_entry_has_fixed_fields():
    data = _load()
    for key, entry in data.items():
        expected = FIELDS if key.startswith("_") else FIELDS | YEAR_FIELDS
        assert expected <= set(entry) <= expected | OPTIONAL_FIELDS, key
        assert entry["confidence"] in {"high", "medium", "low"}, key
        assert entry["weights_match"] in {True, False, None}, key
        assert isinstance(entry["printed_page"], str), key
        if "must_know" in entry:      # 有提醒就一定要有簡章截圖可以對照
            lines = entry["must_know"]
            assert entry["image"] and isinstance(lines, list) and lines, key
            assert all(isinstance(line, str) and line.strip() for line in lines), key
        if entry["page"] is None:
            assert entry["image"] is None and entry["note"], key  # 沒有頁碼一定要說明原因
        else:
            assert isinstance(entry["page"], int) and entry["page"] >= 1, key
            assert entry["pdf_url"].startswith("https://"), key


def test_every_seed_program_has_an_entry():
    data = _load()
    programs = _seed_programs()
    assert set(programs) <= set(data)
    for key, program in programs.items():
        code, year = key.split("|")
        assert data[key]["school"] == program["school"]
        assert data[key]["department"] == program["department"]
        if data[key]["image"]:
            assert data[key]["image"] == f"img/prospectus/{code}_{year}.webp"


def test_images_exist_and_total_size_under_limit():
    data = _load()
    images = {entry["image"] for entry in data.values() if entry["image"]}
    for image in images:
        path = STATIC / image
        assert path.exists(), image
        assert path.read_bytes()[8:12] == b"WEBP", image
    total = sum((STATIC / image).stat().st_size for image in images)
    assert total < 30 * 1024 * 1024


def test_technical_bonus_entry():
    entry = _load()["_technical_bonus|116"]
    assert entry["pdf_url"] == "https://www.jctv.ntut.edu.tw/downloads/116/enter/116enter_general.pdf"
    assert entry["printed_page"] == "第11頁"
    assert entry["image"] == "img/prospectus/technical_bonus_116.webp"


# ---- 12-02 使用者錄影回報：每個校系都要有截圖、原始連結，不能讓人以為舊簡章是今年的

def _programs():
    return {k: v for k, v in _load().items() if not k.startswith("_")}


def test_every_program_has_screenshot_file_and_link():
    for key, entry in _programs().items():
        assert entry["image"], key
        assert (STATIC / entry["image"]).exists(), key
        link = entry.get("link_url") or entry["pdf_url"]
        assert link and link.startswith("https://"), key
        assert entry["page"], key


def test_year_status_and_note_for_every_program():
    for key, entry in _programs().items():
        year = key.split("|")[1]
        assert entry["year_status"] in YEAR_STATUSES, key
        assert entry["checked_at"] in ("2026-12-02", "2026-12-17"), key
        note = entry["latest_note"]
        if year == "116":
            assert entry["year_status"] == "latest", key
        else:
            assert year == "115", key
            assert entry["year_status"] != "latest", key
            if entry["year_status"] in ("not_announced", "current"):
                assert "116 學年度簡章尚未公告" in note, key
            else:  # 116 技優甄審已公告，但沒有這個校系或已有新版
                assert "116 學年度" in note and "已公告" in note, key


def test_116_general_prospectus_rows_are_latest_and_115_general_rows_are_not():
    for key, entry in _programs().items():
        if entry["pdf_url"].endswith("/116/enter/116enter_general.pdf"):
            assert key.endswith("|116") and entry["year_status"] == "latest", key
        if entry["pdf_url"].endswith("/115/enter/115enter_general.pdf"):
            assert entry["year_status"] in ("not_offered", "superseded"), key


def test_no_program_year_beyond_116():
    # 12-02：資料庫曾出現 208003 的 117 學年度（網址是 116 簡章）；種子與對照檔都不能有 116 以後的學年度
    for key in _programs():
        assert int(key.split("|")[1]) <= 116, key
    for key in _seed_programs():
        assert int(key.split("|")[1]) <= 116, key


def test_hdut_night_program_moved_to_116():
    data = _programs()
    entry = data["NIGHT-HDUT-CSIE|116"]
    assert "NIGHT-HDUT-CSIE|115" not in data
    assert entry["pdf_url"] == "https://regst.hdut.edu.tw/ezfiles/9/1009/img/340/119968504.pdf"
    assert entry["page"] == 9 and entry["year_status"] == "latest"


def test_official_sources_only():
    # 簡章來源只用學校或招聯會網域（北商原本連到空大網站，12-02 改連北商招生網公告）
    for key, entry in _programs().items():
        host = (entry.get("link_url") or entry["pdf_url"]).split("/")[2]
        assert host.endswith(".edu.tw"), key
        assert "nou.edu.tw" not in host, key
