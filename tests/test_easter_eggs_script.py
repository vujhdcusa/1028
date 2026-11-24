"""備審資料頁的彩蛋腳本不能在載入時丟例外（NodeList 沒有 flatMap，丟了之後里程碑提示也不會跑）。（僅為測試資料）"""
from pathlib import Path


def test_no_flatmap_on_nodelist():
    script = Path(__file__).resolve().parents[1] / "app" / "static" / "js" / "easter-eggs.js"
    assert ".flatMap(" not in script.read_text(encoding="utf-8")
