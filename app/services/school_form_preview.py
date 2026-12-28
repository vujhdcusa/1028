"""學校指定表件的圖片（2026-12-17 使用者：附錄要有圖，不用下載就看得到長什麼樣子）。

- 北商表 A、表 B 的原檔是 Word，圖已經先轉好放在 static/img/school_forms/。
- 其他學校的表是 PDF：用系統存的那一份轉第一頁；還沒存的先向學校網站拿一次再存起來。
- 轉不出來就不顯示圖，下載連結還是在。
"""
from functools import lru_cache
from io import BytesIO

from app.services.admission_required_forms import required_forms
from app.services.pdf_lock import one_at_a_time

WIDTH = 1100


def first_page(program, number):
    """回傳 WebP 圖檔內容；沒有這張表或轉不出來回傳 None。"""
    from app.services import package_zip
    forms = required_forms(program)
    items = forms["items"] if forms else ()
    if not 1 <= number <= len(items) or items[number - 1].get("images"):
        return None
    content, _reason = package_zip.blank_pdf(program, number)
    return _render(content) if content else None


def can_preview(item):
    """這張表有沒有機會轉成圖：有網址，而且是 PDF。"""
    url = (item.get("url") or "").split("#")[0].lower()
    return bool(item.get("images")) or bool(url and (item.get("form_pages") or url.endswith(".pdf")))


@lru_cache(maxsize=32)
@one_at_a_time
def _render(content):
    import pypdfium2 as pdfium
    try:
        page = pdfium.PdfDocument(content)[0]
        image = page.render(scale=WIDTH / page.get_width()).to_pil().convert("RGB")
    except Exception:                    # 壞檔、加密檔：沒有圖，不影響頁面
        return None
    output = BytesIO()
    image.save(output, "WEBP", quality=80)
    return output.getvalue()
