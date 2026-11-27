"""G2：掃描 app/ 底下呼叫 AI 的地方，每一個都要列在 ai_catalog。新增 AI 功能卻忘了列進來，這裡會失敗。"""
import re
from pathlib import Path

from app.services import ai_catalog

ROOT = Path(__file__).resolve().parents[1]
CALL = re.compile(r"\bgenerate_json\(")


def call_sites():
    sites = []
    for path in sorted((ROOT / "app").rglob("*.py")):
        rel = path.relative_to(ROOT).as_posix()
        if rel in ai_catalog.DEFINERS or rel == "app/services/ai_catalog.py":  # 清單檔的說明文字會提到呼叫名稱
            continue
        if CALL.search(path.read_text(encoding="utf-8")):
            sites.append(rel)
    return sites


def test_every_ai_call_site_is_in_catalog():
    sites = call_sites()
    assert len(sites) >= 10  # 掃描本身有效（目前十幾個檔案）
    missing = [rel for rel in sites if rel not in ai_catalog.all_modules()]
    assert not missing, f"這些檔案呼叫 AI，但沒有列進 app/services/ai_catalog.py：{missing}"


def test_catalog_modules_exist_and_keys_unique():
    for item in ai_catalog.ITEMS:
        for rel in item["modules"]:
            assert (ROOT / rel).is_file(), rel
    keys = [item["key"] for item in ai_catalog.ITEMS]
    assert len(keys) == len(set(keys))
    assert {item["group"] for item in ai_catalog.ITEMS} <= {code for code, _ in ai_catalog.GROUPS}


def test_catalog_has_required_features():
    names = "".join(item["name"] for item in ai_catalog.ITEMS)
    for word in ("自傳草稿", "自傳小助手", "小助手聊天", "實習與學習檔案", "專題作品", "獎懲紀錄", "學期檢視", "畢業規定",
                 "導師班級", "實習履歷自傳", "簡章", "巡檢", "資安檢查"):
        assert word in names, word


def test_ocr_is_not_an_ai_call_site():
    """OCR 是本機文字辨識，不是 AI：不在清單裡，也不算呼叫點。"""
    for item in ai_catalog.ITEMS:
        assert "ocr" not in item["key"].lower()
        assert not any("ocr" in rel.lower() for rel in item["modules"])
    assert not any("ocr" in rel.lower() for rel in call_sites())
