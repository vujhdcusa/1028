"""每個送出（POST）的表單都要帶 csrf_token；測試環境不檢查 CSRF，所以用掃描模板的方式把關。（僅為測試資料）"""
import re
from pathlib import Path

TEMPLATES = Path(__file__).resolve().parents[1] / "app" / "templates"
FORM = re.compile(r'<form\b[^>]*method="post"[^>]*>.*?</form>', re.S | re.I)


def test_every_post_form_has_csrf_token():
    missing = []
    for path in sorted(TEMPLATES.rglob("*.html")):
        text = path.read_text(encoding="utf-8")
        for match in FORM.finditer(text):
            if "csrf_token" not in match.group(0):
                missing.append(f"{path.name}:{text[:match.start()].count(chr(10)) + 1}")
    assert missing == []
