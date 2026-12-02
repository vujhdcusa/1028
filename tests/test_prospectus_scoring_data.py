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
        assert set(entry) == FIELDS, key
        assert entry["confidence"] in {"high", "medium", "low"}, key
        assert entry["weights_match"] in {True, False, None}, key
        assert isinstance(entry["printed_page"], str), key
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
