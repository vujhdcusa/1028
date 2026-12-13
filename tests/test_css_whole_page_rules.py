"""12-13 效能：掛在整頁最外層、又選到全部子元素的 :has() 規則，會讓任何一個字變動都重算整頁（實習履歷改一個字 17 毫秒）。"""
import re
from pathlib import Path

CSS = Path(__file__).resolve().parents[1] / "app" / "static" / "css"


def test_no_has_rule_on_main_selects_every_child():
    bad = []
    for path in CSS.rglob("*.css"):
        text = re.sub(r"/\*.*?\*/", "", path.read_text(encoding="utf-8"), flags=re.S)
        for selector in re.findall(r"([^{}]+)\{", text):
            if re.search(r"(html|body|main)[^\s,>]*:has\([^{]*\)\s*>?\s*\*\s*(,|$)", selector.strip()):
                bad.append(f"{path.name}: {selector.strip()[:80]}")
    assert bad == [], "改成由模板在 main 或 body 加 class（例如 has-wb-page）"


def test_scroll_effect_is_not_written_on_the_root_element():
    script = (CSS.parent / "js" / "layout-v3" / "student-sidebar.js").read_text(encoding="utf-8")
    assert 'root.style.setProperty("--v3-edge' not in script
