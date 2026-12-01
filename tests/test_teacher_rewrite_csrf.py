"""導師自傳「小助手幫我改」：防偽驗證碼要放標頭、錯誤要講原因、改寫要正體中文（2026-12-01 公開站實測回 400）。僅為測試資料。"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_rewrite_fetch_sends_csrf_header_not_only_json_body():
    html = (ROOT / "app/templates/teacher_autobiography_edit.html").read_text(encoding="utf-8")
    start = html.index("teacher.autobiography_teacher_assistant_rewrite")
    block = html[start:start + 1600]
    assert '"X-CSRFToken": "{{ csrf_token() }}"' in block  # 伺服器只讀表單欄位或這個標頭
    assert "r.json().catch(" in block  # 回來不是 JSON 時也要說清楚原因
    assert "頁面已過期，請重新整理後再試。" in block


def test_rewrite_prompt_requires_traditional_chinese():
    source = (ROOT / "app/services/autobiography_assistant_service.py").read_text(encoding="utf-8")
    prompt = source[source.index("def generate_rewrite"):source.index("schema = {", source.index("def generate_rewrite"))]
    assert "臺灣正體中文" in prompt and "不可出現簡體字" in prompt


def test_csrf_check_reads_header():
    """防偽檢查本來就接受 X-CSRFToken 標頭（不讀 JSON 內容），所以修頁面而不是改檢查。"""
    source = (ROOT / "app/security.py").read_text(encoding="utf-8")
    assert 'request.headers.get("X-CSRFToken")' in source and "get_json" not in source
